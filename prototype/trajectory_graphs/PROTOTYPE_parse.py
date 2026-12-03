"""PROTOTYPE (throwaway): parse SMDD-Bench transcripts into rough trajectory graphs.

Question: what node taxonomy and dependency edges does the data support?
Run: python3 -I PROTOTYPE_parse.py   (writes graphs.json next to this file)
Rough heuristics only; the point is to react to the output, not to trust it.
"""
import json, os, re, collections

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TR = os.path.join(ROOT, "data", "traces")
OUT = os.path.join(os.path.dirname(__file__), "graphs.json")


# ---------- parsing ----------
def parse(path):
    txt = open(path).read()
    txt = txt.split("\n---\n## Summary")[0]
    turns = re.split(r"^## Turn (\d+)\s*$", txt, flags=re.M)[1:]
    calls = []
    for i in range(0, len(turns), 2):
        tno, body = int(turns[i]), turns[i + 1]
        parts = re.split(r"^\*\*Tool Call:\*\* ", body, flags=re.M)
        lead = parts[0]
        m = re.search(r"\*\*Assistant:\*\*(.*)", lead, flags=re.S)
        lead_text = m.group(1).strip() if m else ""
        for j, part in enumerate(parts[1:]):
            name = part.split("\n", 1)[0].strip()
            rest = part.split("\n", 1)[1] if "\n" in part else ""
            reasoning = ""
            rm = re.search(r"^> \*\*Reasoning:\*\*(.*?)(?=\n\n|\n```)", rest, flags=re.S | re.M)
            if rm:
                reasoning = rm.group(1).strip()
            code = ""
            cm = re.search(r"```(?:python|json)?\n(.*?)\n```", rest, flags=re.S)
            if cm:
                code = cm.group(1)
            res = ""
            rr = re.search(r"\*\*Result:\*\*\s*```\n?(.*?)\n?```", rest, flags=re.S)
            if rr:
                res = rr.group(1)
            calls.append(dict(turn=tno, tool=name, reasoning=reasoning,
                              lead=lead_text if j == 0 else "", code=code, result=res))
        if "**Submitted:**" in body and not parts[1:]:
            calls.append(dict(turn=tno, tool="submit", reasoning="", lead=lead_text, code="", result=""))
    return calls


# ---------- node taxonomy (deterministic skeleton) ----------
def node_type(c):
    t, code, res = c["tool"], c["code"], c["result"]
    if t == "predict_boltz":
        return "BOLTZ"
    if t == "predict_admet":
        return "ADMET"
    if t == "submit":
        return "SUBMIT"
    is_err = bool(re.search(r"Traceback \(most recent|^Error|^ERROR", res, flags=re.M))
    if is_err:
        return "ERROR"
    if re.search(r"solution\.smi", code) and re.search(r"open\(|write", code):
        return "WRITE_SOLUTION"
    if re.search(r"PAINS|Brenk|FilterCatalog", code):
        return "FILTER_CHECK"
    if re.search(r"ReplaceSubstructs|ReactionFromSmarts|RunReactants|EditableMol|MurckoScaffold|BRICS|candidates\s*=|cands\s*=", code):
        return "ENUMERATE"
    if re.search(r"Descriptors|Crippen|CalcTPSA|sascorer|TanimotoSimilarity|DataStructs", code):
        return "PROPS"
    if re.search(r"os\.listdir|PDBParser|SDMolSupplier|open\(.*(sdf|pdb)", code):
        return "INSPECT"
    return "PY_OTHER"


# ---------- decision labels (rough keyword heuristic on reasoning text) ----------
DECISIONS = [
    ("recover", r"\b(fix|retry|rerun|failed|failure|error|import issue|avoid)\b"),
    ("commit-final", r"\b(final|submit|select(ed)?|best candidate|choose|chosen)\b"),
    ("propose-analogs", r"\b(analog|substitut|replace|swap|modif|bioisoster|fluor|methyl|scaffold)\w*"),
    ("check-constraints", r"\b(constraint|filter|tanimoto|similarity|pains|brenk|sa score)\b"),
    ("predict-property", r"\b(admet|boltz|affinity|binding|cyp|herg|solubility)\b"),
    ("inspect-inputs", r"\b(inspect|examine|read|load|parse|baseline|reference)\b"),
]


def decision(c):
    text = (c["reasoning"] + " " + c["lead"]).lower()
    for lab, rx in DECISIONS:
        if re.search(rx, text):
            return lab
    return "unlabelled"


# ---------- dependency edges: later node reuses a long token from an earlier result ----------
TOKEN = re.compile(r"[A-Za-z0-9@+\-\[\]\(\)=#/\\.%]{14,}")


def build(calls):
    nodes = []
    for i, c in enumerate(calls):
        nodes.append(dict(id=i, turn=c["turn"], type=node_type(c), decision=decision(c),
                          tool=c["tool"], reasoning=c["reasoning"][:400],
                          code=c["code"][:600], result=c["result"][:500]))
    edges = [dict(src=i, dst=i + 1, kind="temporal") for i in range(len(nodes) - 1)]
    res_tokens = [set(TOKEN.findall(c["result"])) for c in calls]
    for j in range(1, len(calls)):
        used = set(TOKEN.findall(calls[j]["code"] + " " + calls[j]["reasoning"]))
        if nodes[j - 1]["type"] == "ERROR":
            edges.append(dict(src=j - 1, dst=j, kind="dependency", why="after error"))
            continue
        for i in range(j - 1, -1, -1):
            if used & res_tokens[i] and i != j - 1:
                edges.append(dict(src=i, dst=j, kind="dependency", why="reuses result token"))
                break
            if used & res_tokens[i] and i == j - 1:
                edges.append(dict(src=i, dst=j, kind="dependency", why="reuses result token"))
                break
    return nodes, edges


def load_index(run):
    return {t["task_id"]: t for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}


def main():
    runs = sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}"))
    # samples: same task across models, plus same target different objectives for one model
    sample = [(r, "smdd_004_A2A_Adenosine_0") for r in runs]
    sample += [("gpt_54_med_full", t) for t in ("smdd_004_A2A_Adenosine_1", "smdd_004_ABL1_0", "smdd_004_ABL1_1")]
    out = []
    for run, task in sample:
        p = f"{TR}/{run}/transcripts/{task}.md"
        nodes, edges = build(parse(p))
        st = load_index(run)[task]["status"]
        out.append(dict(run=run, task=task, status=st, nodes=nodes, edges=edges))
    # corpus-wide rough motif counts: n-grams of node types across all 2380 trajectories
    grams = collections.Counter()
    per_run = collections.defaultdict(collections.Counter)
    seqs = {}
    for run in runs:
        for line in open(f"{TR}/{run}/tasks.txt").read().split():
            nodes, _ = build(parse(f"{TR}/{run}/transcripts/{line}.md"))
            seq = [n["type"] for n in nodes]
            seqs[(run, line)] = seq
            seen = set()
            for k in (3, 4):
                for a in range(len(seq) - k + 1):
                    g = " > ".join(seq[a:a + k])
                    seen.add(g)
            for g in seen:
                grams[g] += 1
                per_run[run][g] += 1
    n = len(seqs)
    top = [dict(gram=g, trajectories=c, share=round(c / n, 3),
                by_run={r: per_run[r][g] for r in runs}) for g, c in grams.most_common(12)]
    types = collections.Counter(t for s in seqs.values() for t in s)
    json.dump(dict(runs=runs, samples=out, top_grams=top, type_counts=types, n_traj=n),
              open(OUT, "w"))
    print("trajectories:", n)
    print("node types:", dict(types))
    for t in top[:8]:
        print(t["share"], t["gram"])


if __name__ == "__main__":
    main()
