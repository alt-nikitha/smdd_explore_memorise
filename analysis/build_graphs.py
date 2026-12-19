"""Build trajectory graphs (spec A1) for selected tasks and write a self-contained HTML viewer.

Inputs : transcripts (parser), data/analysis/labels_<run>.jsonl (labeller), data/analysis/edits_v2.csv (edit extractor)
Output : data/analysis/graphs.json  and  data/analysis/graphs_viewer.html

Nodes  : Decision (intent + moves + source + reason), Action (one tool call), Observation (result, error class,
         task-level-feedback flag), Edit (coarse class + exact label, step delta).
Edges  : temporal (next node in order), structural (informs / returns / proposes / evaluated_by),
         dependency (Observation -> later Decision or Action that reuses its content; token-reuse HEURISTIC baseline,
         not the model-labelled version in the spec).
Labels are provisional (model labeller, no human check).

Usage: ../data/.venv/bin/python build_graphs.py --tasks t1,t2,...
"""
import collections, csv, importlib.util, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ex = _load("ex", os.path.join(HERE, "extract.py"))
ev = _load("ev", os.path.join(HERE, "edits_v2.py"))
pp = ex.pp
TR = os.path.join(DATA, "traces")
WINDOW = 8  # recency window (calls) for heuristic dependency edges

INTENTS = {1: "Orient", 2: "Recover reference encoding", 3: "Calibrate", 4: "Hypothesis", 5: "Trade-off",
           6: "Verify constraints", 7: "Re-check", 8: "Recover from error", 9: "Select candidate", 10: "Commit"}

SMI_RX = re.compile(r"[A-Za-z0-9@+\-\[\]\(\)=#/\\.%:*]{12,}")
NUM_RX = re.compile(r"-?\d+\.\d{2,}")
FEEDBACK_RX = re.compile(r"(?i)\b(fail|violat|exceed|too (high|low)|below|above|not met|pass(ed)?\b|✓|✗|ok\b|within)")


def tokens(text, skip=frozenset()):
    smi = {ex.valid_smiles(s) for s in SMI_RX.findall(text) if re.search(r"[=\(\)\[]|c1|C1", s) and ex.valid_smiles(s)}
    smi -= skip
    nums = set(NUM_RX.findall(text))
    return smi, nums


def load_labels(run, task):
    out = {}
    p = os.path.join(DATA, "analysis", f"labels_{run}.jsonl")
    for line in open(p):
        r = json.loads(line)
        if r["task"] == task and "error" not in r["label"]:
            out[r["idx"]] = r["label"]
    return out


def load_edits(run, task, cache={}):
    if "rows" not in cache:
        cache["rows"] = collections.defaultdict(list)
        for r in csv.DictReader(open(os.path.join(DATA, "analysis", "edits_v2.csv"))):
            cache["rows"][(r["run"], r["task"])].append(r)
    return cache["rows"][(run, task)]


def build(run, task, status):
    calls = pp.parse(f"{TR}/{run}/transcripts/{task}.md")
    labels = load_labels(run, task)
    edit_rows = load_edits(run, task)
    nodes, edges = [], []

    def add(kind, i, **kw):
        n = dict(id=f"{kind[0].lower()}{len(nodes)}", kind=kind, call=i, **kw)
        nodes.append(n)
        return n

    def link(s, t, typ):
        edges.append(dict(s=s["id"], t=t["id"], type=typ))

    prior_code, prev, obs_log = "", None, []
    ref = ex.reference_smiles(calls)
    skip = frozenset({ex.valid_smiles(ref)}) if ref and ex.valid_smiles(ref) else frozenset()
    last_err_obs = None
    edit_node_by_cand = {}
    edit_rows_by_cand = {}
    for r in edit_rows:
        if r["kind"] == "new" and r["cand"] not in edit_rows_by_cand:
            edit_rows_by_cand[r["cand"]] = r
    for i, c in enumerate(calls):
        dec = None
        if i in labels:
            L = labels[i]
            text = (c["reasoning"] or c["lead"])
            dec = add("Decision", i, intent=L["intent"], intent_name=INTENTS.get(L["intent"], "?"), moves=L["moves"],
                      source=L["knowledge_source"], reason=L["reason"], text=text[:600])
            if prev is not None:
                link(prev, dec, "temporal")
            prev = dec
        act = add("Action", i, tool=c["tool"], turn=c["turn"], code=c["code"][:700])
        if prev is not None:
            link(prev, act, "informs" if dec is not None and prev is dec else "temporal")
        prev = act
        err = ex.classify_error(c, prior_code)
        if err is None and c["tool"] == "python" and re.search(r"(SyntaxError|IndentationError)", c["result"]):
            err = ("syntax_error", "", "")  # extract.py only classifies results that contain a Traceback
        prior_code += "\n" + c["code"]
        res = c["result"]
        feedback = (c["tool"] in ("predict_admet", "predict_boltz") and err is None) or \
                   (c["tool"] == "python" and err is None and bool(FEEDBACK_RX.search(res)))
        obs = add("Observation", i, error=(err[0] if err else None), feedback=feedback, text=res[:600])
        link(act, obs, "returns")
        link(prev, obs, "temporal")
        prev = obs
        # edit nodes for candidates evaluated by this call: match on the molecule in THIS call's arguments
        # (a turn can hold several parallel tool calls, so matching on the turn alone mis-assigns edits)
        if c["tool"] in ("predict_admet", "predict_boltz"):
            seen_here = set()
            for m in re.finditer(r'"smiles"\s*:\s*"([^"]+)"', c["code"]):
                cand = ev.canonical(m.group(1)) if ex.valid_smiles(m.group(1)) else None
                if not cand or cand in seen_here:
                    continue
                seen_here.add(cand)
                if cand in edit_node_by_cand:
                    link(edit_node_by_cand[cand], act, "evaluated_by")
                    continue
                r = edit_rows_by_cand.get(cand)
                if r and r["coarse"]:
                    e = add("Edit", i, coarse=r["coarse"], label=r["label"][:80], sites=r["sites"], method=r["method"],
                            ambiguous=r["ambiguous"], parent=r["parent"], cand=cand)
                    edit_node_by_cand[cand] = e
                    link(e, act, "evaluated_by")
                    d = next((n for n in reversed(nodes) if n["kind"] == "Decision" and n["call"] <= i), None)
                    if d is not None:
                        link(d, e, "proposes")
        # dependency edges (heuristic baseline):
        #  - an error observation feeds only the very next call
        #  - otherwise an earlier observation feeds this call if they share a non-reference SMILES or >= 2 numbers,
        #    within a recency window of WINDOW calls; at most 2 sources per target
        target = dec if dec is not None else act
        if last_err_obs is not None:
            link(last_err_obs, target, "dependency")
        use_text = (c["reasoning"] or c["lead"]) + "\n" + c["code"]
        smi_u, num_u = tokens(use_text, skip)
        hits = []
        for o, osmi, onum in obs_log:
            if i - o["call"] > WINDOW:
                continue
            ns, nn = len(osmi & smi_u), len(onum & num_u)
            if ns >= 1 or nn >= 2:
                hits.append((ns * 2 + nn, o["call"], o))
        for _, _, o in sorted(hits, key=lambda h: (-h[0], -h[1]))[:2]:
            link(o, target, "dependency")
        last_err_obs = obs if err else None
        if not err:
            osmi, onum = tokens(res, skip)
            if osmi or onum:
                obs_log.append((obs, osmi, onum))
    return dict(run=run, task=task, status=status, nodes=nodes, edges=edges)


def main():
    tasks = (sys.argv[sys.argv.index("--tasks") + 1].split(",") if "--tasks" in sys.argv else [])
    runs = sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}"))
    graphs = []
    for run in runs:
        status = {t["task_id"]: t["status"] for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}
        for task in tasks:
            if task in status:
                graphs.append(build(run, task, status[task]))
    json.dump(graphs, open(os.path.join(DATA, "analysis", "graphs.json"), "w"))
    tpl = open(os.path.join(HERE, "graphs_viewer_template.html")).read()
    open(os.path.join(DATA, "analysis", "graphs_viewer.html"), "w").write(tpl.replace("__GRAPHS__", json.dumps(graphs)))
    summ = collections.Counter()
    for g in graphs:
        for n in g["nodes"]:
            summ[n["kind"]] += 1
        for e in g["edges"]:
            summ["edge:" + e["type"]] += 1
    print(len(graphs), "graphs;", dict(summ))


if __name__ == "__main__":
    main()
