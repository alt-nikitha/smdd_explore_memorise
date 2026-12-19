"""Parse a task's objectives and hold-constraints from the transcript prompt, and score tool results against them.

Objective line forms (all 2380 transcripts):
  - P: decrease by at least X from baseline B
  - P: increase by at least X from baseline B
  - P: keep within T of baseline (B) (increase|decrease|change tolerance)      # parenthetical meaning unclear: treated as symmetric
Hard constraint also checked here: Boltz binding probability > 0.7.
"""
import json, re

ADMET_KEYS = ["herg", "bbb", "solubility", "cyp3a4", "clearance", "caco2", "ppb", "ames"]
NUM = r"(-?\d+(?:\.\d+)?)"


def parse_task(text):
    """text: transcript head. Returns dict(objectives=[...], holds=[...])."""
    m = re.search(r"Modify the reference ligand to optimize the following properties:(.*?)The output molecule must", text, re.S)
    objectives, holds = [], []
    if not m:
        return dict(objectives=objectives, holds=holds)
    for line in m.group(1).splitlines():
        line = line.strip()
        a = re.match(rf"- (\w+): (decrease|increase) by at least {NUM} from baseline {NUM}", line)
        if a:
            objectives.append(dict(prop=a.group(1), dir=a.group(2), delta=float(a.group(3)), baseline=float(a.group(4))))
            continue
        b = re.match(rf"- (\w+): keep within {NUM} of baseline \({NUM}\)", line)
        if b:
            holds.append(dict(prop=b.group(1), tol=float(b.group(2)), baseline=float(b.group(3))))
    return dict(objectives=objectives, holds=holds)


def _json(result):
    try:
        return json.loads(result.strip())
    except Exception:
        m = re.search(r"\{.*\}", result, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


def measure(tool, result, spec):
    """Per-property measurements for one tool result: [{prop, value, status, delta}].
    status: met | near | wrong (objectives); held | broken (holds); ok | violated (hard constraint)."""
    d = _json(result)
    if not isinstance(d, dict):
        return []
    values = {}
    if tool == "predict_admet":
        values = {k: d[k] for k in ADMET_KEYS if isinstance(d.get(k), (int, float))}
    elif tool == "predict_boltz":
        if isinstance(d.get("affinity_pred_value"), (int, float)):
            values["binding_affinity"] = d["affinity_pred_value"]
        bp = d.get("binding_probability", (d.get("affinity_data") or {}).get("affinity_probability_binary"))
        if isinstance(bp, (int, float)):
            values["binding_probability"] = bp
    out = []
    for o in spec["objectives"]:
        if o["prop"] in values:
            v = values[o["prop"]]
            progress = (o["baseline"] - v) if o["dir"] == "decrease" else (v - o["baseline"])
            st = "met" if progress >= o["delta"] else ("near" if progress > 0 else "wrong")
            out.append(dict(prop=o["prop"], value=v, delta=v - o["baseline"], status=st, role="objective"))
    for h in spec["holds"]:
        if h["prop"] in values:
            v = values[h["prop"]]
            out.append(dict(prop=h["prop"], value=v, delta=v - h["baseline"], role="hold",
                            status="held" if abs(v - h["baseline"]) <= h["tol"] else "broken"))
    if "binding_probability" in values:
        v = values["binding_probability"]
        out.append(dict(prop="binding_probability", value=v, delta=v - 0.7, role="hard", status="ok" if v > 0.7 else "violated"))
    return out


ISSUE = {"near", "wrong", "broken", "violated"}
