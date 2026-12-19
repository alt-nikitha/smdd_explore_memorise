"""Model labeller for reasoning texts, using the river.AI API.

Labels each text with: intent (1-10), up to 3 moves from the frozen taxonomy (codes like B3), and a
knowledge source (required on hypothesis moves). Labels are PROVISIONAL (no human agreement check yet).

Usage:  python3 label_texts.py <model-id> <out.json> [--n N] [--effort none|low|high|max]
Reads RIVER_API_KEY from ../.env (never printed). Temperature 0; every label is stored, since the API has no seed.
"""
import json, os, re, ssl, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
BASE = "https://api.river.ai/v1/chat/completions"
# python.org builds on macOS ship without CA certs: verify against the system bundle instead of disabling checks
_CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem") if os.path.exists("/etc/ssl/cert.pem") else ssl.create_default_context()

INTENTS = {
    1: "Orient: inspect workspace files and the complex",
    2: "Recover the reference encoding (tautomer, protonation) so candidates are built from the loaded molecule",
    3: "Calibrate: baseline ADMET or Boltz on the reference; check scoring details",
    4: "Hypothesis move: propose an edit with a rationale (block metabolism, add polarity, tune lipophilicity, change ring size, ...)",
    5: "Notice and reason about an objective trade-off",
    6: "Verify constraints: Tanimoto, SA, PAINS or Brenk, similarity checks",
    7: "Re-check a surprising result",
    8: "Recover from a tool error (syntax, imports, wrong RDKit function)",
    9: "Select the best candidate from collected results",
    10: "Commit: write solution.smi, verify, submit",
}
SOURCES = ["generic rule", "SAR hunch", "this task's data", "structure-based", "none stated"]


def moves_table():
    """Parse analysis/reasoning_moves.md into {code: name} (groups B, C, D, E)."""
    txt = open(os.path.join(HERE, "reasoning_moves.md")).read()
    codes, group = {}, None
    for line in txt.splitlines():
        m = re.match(r"## ([A-E])\.", line)
        if m:
            group = m.group(1)
            continue
        m = re.match(r"(\d+)\. (.*)", line)
        if m and group in "BCDE":
            name = re.sub(r"[*]|\[mechanical\]\s*", "", m.group(2)).strip()
            codes[f"{group}{m.group(1)}"] = name
    return codes


MOVES = moves_table()


def system_prompt():
    intents = "\n".join(f"{k}. {v}" for k, v in INTENTS.items())
    moves = "\n".join(f"{k}: {v}" for k, v in MOVES.items())
    return f"""You label one short piece of an AI agent's reasoning from a drug-design task (optimizing a ligand under property constraints).
Return JSON only. First write "reason": one or two sentences saying what the text does and why that intent, moves and source fit; then give the labels, which must follow from your reason. Choose:
- intent: the single best high-level intent from this list:
{intents}
- moves: an ordered list (at most 3) of fine-grained reasoning-move codes that the text actually performs, from this list (use [] if none fits):
{moves}
- knowledge_source: REQUIRED when intent is 4 (hypothesis move), else null. One of: {", ".join(SOURCES)}.
  generic rule = general medicinal-chemistry rule with no reference to this task; SAR hunch = chemotype-specific intuition;
  this task's data = cites results observed earlier in this run; structure-based = reasons from pocket contacts or the PDB; none stated = no justification given.
- nothing_fits: true only if no intent fits the text.
Label what the text does, not what it could do."""


SCHEMA = {
    "name": "label",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "reason": {"type": "string"},
            "intent": {"type": "integer", "enum": list(INTENTS)},
            "moves": {"type": "array", "items": {"type": "string", "enum": list(MOVES)}, "maxItems": 3},
            "knowledge_source": {"anyOf": [{"type": "string", "enum": SOURCES}, {"type": "null"}]},
            "nothing_fits": {"type": "boolean"},
        },
        "required": ["reason", "intent", "moves", "knowledge_source", "nothing_fits"],
        "additionalProperties": False,
    },
}


def load_key():
    for line in open(os.path.join(ROOT, ".env")):
        if line.startswith("RIVER_API_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise SystemExit("RIVER_API_KEY not found in .env")


def call(model, text, effort, key, retries=4):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt()},
                     {"role": "user", "content": "Text to label:\n\n" + text[:4000]}],
        "temperature": 0,
        "response_format": {"type": "json_schema", "json_schema": SCHEMA},
        "max_completion_tokens": 3000,
    }
    if effort:
        body["reasoning_effort"] = effort
    req = urllib.request.Request(BASE, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=600, context=_CTX) as r:
                d = json.load(r)
            msg = d["choices"][0]["message"]
            return json.loads(msg["content"]), d.get("usage", {})
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and a < retries - 1:
                time.sleep(2 ** a + 1)
                continue
            return {"error": f"HTTP {e.code}: {e.read()[:200].decode(errors='replace')}"}, {}
        except Exception as e:  # malformed JSON, timeout
            if a < retries - 1:
                time.sleep(2)
                continue
            return {"error": f"{type(e).__name__}: {str(e)[:200]}"}, {}


def main():
    model, out = sys.argv[1], sys.argv[2]
    n = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 55
    effort = sys.argv[sys.argv.index("--effort") + 1] if "--effort" in sys.argv else None
    key = load_key()
    items = json.load(open(os.path.join(ROOT, "data/analysis/label_key.json")))[:n]
    res = []
    for it in items:
        lab, usage = call(model, it["text"], effort, key)
        res.append({"id": it["id"], "label": lab, "usage": usage})
        print(it["id"], lab if "error" in lab else (lab["intent"], lab["moves"], lab["knowledge_source"]), flush=True)
    json.dump({"model": model, "effort": effort, "results": res}, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()


# ---------------- batch mode: several texts per request ----------------
def batch_schema():
    item = dict(SCHEMA["schema"])
    props = {"n": {"type": "integer"}, **item["properties"]}
    item = {**item, "properties": props, "required": ["n"] + item["required"]}
    return {"name": "labels", "strict": True,
            "schema": {"type": "object", "properties": {"labels": {"type": "array", "items": item}},
                       "required": ["labels"], "additionalProperties": False}}


def call_batch(model, texts, effort, key, retries=4):
    """Label len(texts) texts in one request. Returns (list of label-or-error dicts aligned to texts, usage)."""
    numbered = "\n\n".join(f"[{i + 1}]\n{t[:2000]}" for i, t in enumerate(texts))
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt() + f"\nYou will get {len(texts)} numbered texts. Label each one independently, "
             "in order, returning one object per text with n set to its number."},
            {"role": "user", "content": "Texts to label:\n\n" + numbered}],
        "temperature": 0,
        "response_format": {"type": "json_schema", "json_schema": batch_schema()},
        "max_completion_tokens": 400 * len(texts) + 500,
    }
    if effort:
        body["reasoning_effort"] = effort
    req = urllib.request.Request(BASE, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = "unknown"
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=600, context=_CTX) as r:
                d = json.load(r)
            got = json.loads(d["choices"][0]["message"]["content"])["labels"]
            by_n = {x["n"]: {k: v for k, v in x.items() if k != "n"} for x in got}
            return [by_n.get(i + 1, {"error": "missing from batch"}) for i in range(len(texts))], d.get("usage", {})
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            if e.code in (429, 503) and a < retries - 1:
                time.sleep(2 ** a + 1)
                continue
            break
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:150]}"
            if a < retries - 1:
                time.sleep(2)
                continue
    return [{"error": err}] * len(texts), {}
