"""Trajectory graphs, schema v2 (finer-grained): Decision, Hypothesis, Action, Observation, Measurement, Edit.

Differences from build_graphs.py (v1):
  * Hypothesis node (only for intent I4): targeted property, expected direction, knowledge source.
  * Measurement nodes: one per property returned by an ADMET/Boltz call, scored deterministically against the task prompt
    (objective met / near / wrong, hold held / broken, hard constraint ok / violated). No labeller involved.
  * feedback edges: a Measurement with an issue (near / wrong / broken / violated) -> the next Hypothesis, flagged
    `responsive` when that Hypothesis targets one of the call's issue properties. Replaces the token-reuse heuristic.
Labels are provisional (model labeller, no human check). Hold-constraint tolerance is treated as symmetric.

Usage: ../data/.venv/bin/python build_graphs2.py
"""
import collections, csv, importlib.util, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "..", "data")
import task_spec as ts


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ex = _load("ex", os.path.join(HERE, "extract.py"))
ev = _load("ev", os.path.join(HERE, "edits_v2.py"))
pp = ex.pp
TR = os.path.join(DATA, "traces")
TASKS = ["smdd_004_ABL1_11", "smdd_004_CYP19A1_7", "smdd_004_CYP1B1_4", "smdd_004_Cathepsin_K_13", "smdd_004_EGFR_17"]
LOOSE_MOVES = {"B2", "B8", "B9", "C3"}   # edit site, pivot, rule out an edit class, diagnose a failure


def build(run, task, status, labels, edit_rows_by_cand):
    path = f"{TR}/{run}/transcripts/{task}.md"
    spec = ts.parse_task(open(path).read().split("## Turn 1")[0])
    calls = pp.parse(path)
    nodes, edges = [], []

    def add(kind, i, **kw):
        n = dict(id=f"{kind[:2].lower()}{len(nodes)}", kind=kind, call=i, **kw)
        nodes.append(n)
        return n

    def link(s, t, typ, **kw):
        edges.append(dict(s=s["id"], t=t["id"], type=typ, **kw))

    prev, prior_code = None, ""
    edit_by_cand = {}
    for i, c in enumerate(calls):
        L = labels.get(f"{run}|{task}|{i}")
        dec = hyp = None
        if L and "error" not in L:
            dec = add("Decision", i, intent=L["intent"], nodes_=L["nodes"], reason=L["reason"],
                      text=(c["reasoning"] or c["lead"])[:600])
            if prev is not None:
                link(prev, dec, "temporal")
            prev = dec
            if L["intent"] == "I4":
                hyp = add("Hypothesis", i, targets=L["targets"], source=L["knowledge_source"])
                link(dec, hyp, "has")
        act = add("Action", i, tool=c["tool"], turn=c["turn"], code=c["code"][:700])
        link(dec if dec is not None else prev, act, "informs") if (dec is not None or prev is not None) else None
        prev = act
        err = ex.classify_error(c, prior_code)
        if err is None and c["tool"] == "python" and re.search(r"(SyntaxError|IndentationError)", c["result"]):
            err = ("syntax_error", "", "")
        prior_code += "\n" + c["code"]
        obs = add("Observation", i, error=(err[0] if err else None), text=c["result"][:600])
        link(act, obs, "returns")
        prev = obs
        meas = [] if err else ts.measure(c["tool"], c["result"], spec)
        for m in meas:
            mn = add("Measurement", i, **m)
            link(obs, mn, "measures")
        issues = {m["prop"] for m in meas if m["status"] in ts.ISSUE}
        obs["issues"] = sorted(issues)
        obs["measured"] = bool(meas)
        # edits evaluated by this call (matched on the molecule in THIS call's arguments)
        if c["tool"] in ("predict_admet", "predict_boltz"):
            seen = set()
            for mm in re.finditer(r'"smiles"\s*:\s*"([^"]+)"', c["code"]):
                cand = ev.canonical(mm.group(1)) if ex.valid_smiles(mm.group(1)) else None
                if not cand or cand in seen:
                    continue
                seen.add(cand)
                if cand in edit_by_cand:
                    link(edit_by_cand[cand], act, "evaluated_by")
                    continue
                r = edit_rows_by_cand.get(cand)
                if r and r["coarse"]:
                    e = add("Edit", i, coarse=r["coarse"], label=r["label"][:80], sites=r["sites"], method=r["method"],
                            ambiguous=r["ambiguous"], parent=r["parent"], cand=cand)
                    edit_by_cand[cand] = e
                    link(e, act, "evaluated_by")
                    h = next((n for n in reversed(nodes) if n["kind"] == "Hypothesis" and n["call"] <= i), None)
                    d = next((n for n in reversed(nodes) if n["kind"] == "Decision" and n["call"] <= i), None)
                    if h is not None:
                        link(h, e, "proposes")
                    elif d is not None:
                        link(d, e, "proposes")
    # feedback edges: a call with issues -> the next Hypothesis
    hyps = sorted((n for n in nodes if n["kind"] == "Hypothesis"), key=lambda n: n["call"])
    decs_by_call = {n["call"]: n for n in nodes if n["kind"] == "Decision"}
    for o in (n for n in nodes if n["kind"] == "Observation" and n.get("issues")):
        nxt = next((h for h in hyps if h["call"] > o["call"]), None)
        if nxt is None:
            o["feedback"] = "no_next_hypothesis"
            continue
        strict = any(t["property"] in o["issues"] for t in nxt["targets"])
        d = decs_by_call.get(nxt["call"])
        loose = strict or bool(d and set(d["nodes_"]) & LOOSE_MOVES)
        o["feedback"] = "responsive" if strict else ("loose" if loose else "unresponsive")
        link(o, nxt, "feedback", strict=strict, loose=loose)
    return dict(run=run, task=task, status=status, spec=spec, nodes=nodes, edges=edges)


def main():
    labels = {x["id"]: x["label"] for x in json.load(open(os.path.join(DATA, "analysis", "labels_v3_5tasks.json")))}
    rows = collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(DATA, "analysis", "edits_v2.csv"))):
        if r["kind"] == "new" and r["cand"] not in rows[(r["run"], r["task"])]:
            rows[(r["run"], r["task"])][r["cand"]] = r
    graphs = []
    for run in sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}")):
        status = {t["task_id"]: t["status"] for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}
        for task in TASKS:
            if task in status:
                graphs.append(build(run, task, status[task], labels, rows[(run, task)]))
    json.dump(graphs, open(os.path.join(DATA, "analysis", "graphs2.json"), "w"))
    tree = json.load(open(os.path.join(DATA, "analysis", "induction", "taxonomy_frozen.json")))
    tpl = open(os.path.join(HERE, "graphs2_viewer_template.html")).read()
    open(os.path.join(DATA, "analysis", "graphs2_viewer.html"), "w").write(
        tpl.replace("__GRAPHS__", json.dumps(graphs)).replace("__TREE__", json.dumps({k: dict(name=v["name"]) for k, v in tree.items()})))
    c = collections.Counter()
    for g in graphs:
        for n in g["nodes"]:
            c[n["kind"]] += 1
        for e in g["edges"]:
            c["edge:" + e["type"]] += 1
        for n in g["nodes"]:
            if n["kind"] == "Observation" and n.get("feedback"):
                c["fb:" + n["feedback"]] += 1
    print(len(graphs), "graphs;", dict(c))


if __name__ == "__main__":
    main()
