"""Script recurrence with subgraph scripts (WL subtrees) instead of 3-6 step windows.

A SCRIPT of one model = a depth-h WL subtree (a node with its neighbourhood up to h edges, typed edges and labels) that occurs in
>= k distinct tasks of that model, spanning >= 2 targets. Recurrence of a trajectory = share of its nodes whose depth-h subtree is a
script. Baseline: labels are permuted among nodes of the SAME KIND within each trajectory (edges kept), so label frequencies and the
graph's wiring are unchanged and only which node carries which label is scrambled.
Scopes: 'whole' = full graph; 'chem' = Action and Observation nodes removed and error classes hidden (the chemistry-only graph used for
fingerprinting). Labels provisional; five tasks per model.
Usage: ../data/.venv/bin/python recurrence_wl.py
"""
import collections, copy, hashlib, json, random, sys
import numpy as np
sys.path.insert(0, ".")
import similarity as sim, recurrence as rc

H_MAX = 3


def scope_graph(g, scope):
    """'whole': the full graph. 'chem': decisions (error recovery removed), hypotheses, edits and measurements of non-errored calls,
    rewired so no node is left isolated: decisions stay chained in time; each measurement hangs off the decision of its call (or the
    nearest earlier one); an edit points to the measurements of the call that evaluated it; feedback runs from the decision of the call
    that showed the problem to the next hypothesis."""
    if scope == "whole":
        return g
    N = {n["id"]: n for n in g["nodes"]}
    bad = {n["call"] for n in g["nodes"] if n["kind"] == "Observation" and n["error"]}
    keep = {n["id"]: n for n in g["nodes"] if n["kind"] in ("Decision", "Hypothesis", "Edit", "Measurement")
            and n["call"] not in bad and not (n["kind"] == "Decision" and n["intent"] == "I8")}
    decs = sorted((n for n in keep.values() if n["kind"] == "Decision"), key=lambda n: n["call"])

    def dec_for(call):
        prev = [d for d in decs if d["call"] <= call]
        return prev[-1] if prev else None
    edges = []
    for a_, b_ in zip(decs, decs[1:]):
        edges.append(dict(s=a_["id"], t=b_["id"], type="temporal"))
    for e in g["edges"]:
        if e["type"] in ("has", "proposes") and e["s"] in keep and e["t"] in keep:
            edges.append(dict(s=e["s"], t=e["t"], type=e["type"]))
    for n in keep.values():
        if n["kind"] == "Measurement":
            d = dec_for(n["call"])
            if d is not None:
                edges.append(dict(s=d["id"], t=n["id"], type="measures"))
    meas_by_call = collections.defaultdict(list)
    for n in keep.values():
        if n["kind"] == "Measurement":
            meas_by_call[n["call"]].append(n["id"])
    for e in g["edges"]:
        if e["type"] == "evaluated_by" and e["s"] in keep:
            for m in meas_by_call.get(N[e["t"]]["call"], []):
                edges.append(dict(s=e["s"], t=m, type="evaluated"))
        if e["type"] == "feedback" and e["t"] in keep:
            d = dec_for(N[e["s"]]["call"])
            if d is not None and d["id"] != e["t"]:
                edges.append(dict(s=d["id"], t=e["t"], type="feedback"))
    x = dict(g); x["nodes"] = list(keep.values()); x["edges"] = edges
    return x


def prep(g):
    outs, ins = collections.defaultdict(list), collections.defaultdict(list)
    for e in g["edges"]:
        outs[e["s"]].append((e["type"], e["t"])); ins[e["t"]].append((e["type"], e["s"]))
    return outs, ins


def sigs(g, labels, outs, ins):
    """labels: {node id: str}. Returns {h: [signature per node]} for h = 1..H_MAX (node order = g['nodes'])."""
    cur, res = dict(labels), {}
    for h in range(1, H_MAX + 1):
        new = {}
        for n in g["nodes"]:
            i = n["id"]
            o = sorted(t + ">" + cur[x] for t, x in outs[i]); k = sorted(t + "<" + cur[x] for t, x in ins[i])
            new[i] = hashlib.md5((cur[i] + "|" + ",".join(o) + "|" + ",".join(k)).encode()).hexdigest()[:12]
        cur = new
        res[h] = [cur[n["id"]] for n in g["nodes"]]
    return res


def shuffled_labels(g, labels, rng):
    by_kind = collections.defaultdict(list)
    for n in g["nodes"]:
        by_kind[n["kind"]].append(n["id"])
    out = {}
    for ids in by_kind.values():
        vals = [labels[i] for i in ids]; rng.shuffle(vals)
        out.update(zip(ids, vals))
    return out


def coverage(graphs, sig_by_graph, h, k):
    """Per graph: share of nodes in scripts. Scripts are mined per model."""
    res = [0.0] * len(graphs)
    for model in {g["run"] for g in graphs}:
        ix = [i for i, g in enumerate(graphs) if g["run"] == model]
        tasks, targets = collections.defaultdict(set), collections.defaultdict(set)
        for i in ix:
            for s in set(sig_by_graph[i][h]):
                tasks[s].add(graphs[i]["task"]); targets[s].add(rc.split_task(graphs[i]["task"]))
        scripts = {s for s in tasks if len(tasks[s]) >= k and len(targets[s]) >= 2}
        for i in ix:
            sg = sig_by_graph[i][h]
            res[i] = sum(s in scripts for s in sg) / len(sg)
    return res


def run(graphs, scope, ks=(3, 4), perms=100, seed=1, level="coarse"):
    gs = [scope_graph(g, scope) for g in graphs]
    pre = [prep(g) for g in gs]
    labs = [{n["id"]: sim.label(n, level) for n in g["nodes"]} for g in gs]
    obs_sigs = [sigs(g, l, *p) for g, l, p in zip(gs, labs, pre)]
    rng = random.Random(seed)
    models = sorted({g["run"] for g in gs})
    null = {(h, k): [] for h in range(1, H_MAX + 1) for k in ks}
    for _ in range(perms):
        ps = [sigs(g, shuffled_labels(g, l, rng), *p) for g, l, p in zip(gs, labs, pre)]
        for h in range(1, H_MAX + 1):
            for k in ks:
                null[(h, k)].append(coverage(gs, ps, h, k))
    table = {}
    for h in range(1, H_MAX + 1):
        for k in ks:
            ob = coverage(gs, obs_sigs, h, k); nl = np.array(null[(h, k)])      # perms x graphs
            for m in models:
                ix = [i for i, g in enumerate(gs) if g["run"] == m]
                dist = np.sort(nl[:, ix].mean(axis=1))
                table[(m, h, k)] = dict(observed=float(np.mean([ob[i] for i in ix])), baseline=float(dist.mean()), p95=float(dist[int(0.95 * len(dist)) - 1]))
    return table


if __name__ == "__main__":
    graphs = json.load(open("../data/analysis/graphs2.json"))
    out = {}
    for scope in ("whole", "chem"):
        t = run(graphs, scope)
        out[scope] = {f"{m}|{h}|{k}": v for (m, h, k), v in t.items()}
        print(f"\n=== scope: {scope} (WL subtree scripts; baseline = labels shuffled within node kind) ===")
        print(f"{'model':24s} h k observed baseline (p95)  excess")
        for (m, h, k), v in t.items():
            if k == 3:
                print(f"{m[:24]:24s} {h} {k}   {v['observed']:.2f}    {v['baseline']:.2f} ({v['p95']:.2f})  {v['observed']-v['baseline']:+.2f} {'*' if v['observed']>v['p95'] else ' '}")
    json.dump(out, open("/private/tmp/claude-501/s/155447469044/scratchpad/dash/recurrence_wl_raw.json", "w"))
