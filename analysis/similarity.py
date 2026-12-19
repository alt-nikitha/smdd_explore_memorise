"""Transition-based trajectory similarity (metric 1): per-model intersection-over-union and same-model nearest neighbour.

A TRANSITION is (typed source node, edge type, typed target node) from a schema-v2 graph, or a consecutive pair of
chemistry-layer tokens ("behavioural" view, matches the 2-node case of script mining). Node type labels:
  Decision: intent | Hypothesis: targeted properties (fine: +direction, source) | Action: tool
  Observation: error class / issue / ok | Measurement: property:status | Edit: coarse class (fine: exact label)

Per model:   IoU  = |intersection over all its trajectories| / |union|
             pair = mean pairwise Jaccard between its trajectories
             half = share of the union present in at least half of its trajectories
Nearest neighbour: for each trajectory, the most similar trajectory of ANY OTHER TASK (same-task trajectories are other models
solving the same problem, so they are excluded); report how often it is from the same model, against chance.
Labels provisional; 5 trajectories per model at the current scope.
Usage: python3 similarity.py [graphs2.json]
"""
import collections, itertools, json, sys
sys.path.insert(0, ".")
import recurrence as rc

ARROW = {"up": "+", "down": "-", "hold": "="}


def label(n, level):
    k = n["kind"]
    if k == "Decision":
        return "D:" + n["intent"] + (("|" + ",".join(sorted(n["nodes_"]))) if level == "fine" else "")
    if k == "Hypothesis":
        if level == "fine":
            return "H:" + (",".join(sorted(t["property"] + ARROW[t["direction"]] for t in n["targets"])) or "-") + "|" + (n["source"] or "-")
        return "H:" + (",".join(sorted(t["property"] for t in n["targets"])) or "-")
    if k == "Action":
        return "A:" + n["tool"]
    if k == "Observation":
        return "O:" + (n["error"] or ("issue" if n.get("issues") else "ok"))
    if k == "Measurement":
        return f"M:{n['prop']}:{n['status']}"
    return "E:" + n["coarse"] + (("|" + n["label"]) if level == "fine" else "")


def edge_transitions(g, level):
    N = {n["id"]: n for n in g["nodes"]}
    return collections.Counter((label(N[e["s"]], level), e["type"], label(N[e["t"]], level)) for e in g["edges"])


def chem_transitions(g, level):
    toks = [t for t, _, _ in rc.tokens(g, level)]
    return collections.Counter(zip(toks, toks[1:]))


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def ruzicka(a, b):
    keys = set(a) | set(b)
    mx = sum(max(a[k], b[k]) for k in keys)
    return sum(min(a[k], b[k]) for k in keys) / mx if mx else 1.0


def per_model(graphs, fn):
    by = collections.defaultdict(list)
    for g, c in zip(graphs, fn):
        by[g["run"]].append(set(c))
    out = {}
    for m, sets in sorted(by.items()):
        inter, union = set.intersection(*sets), set.union(*sets)
        pair = sum(jaccard(a, b) for a, b in itertools.combinations(sets, 2)) / (len(sets) * (len(sets) - 1) / 2)
        half = sum(1 for t in union if sum(t in s for s in sets) * 2 >= len(sets)) / len(union)
        out[m] = dict(n=len(sets), union=len(union), inter=len(inter), iou=len(inter) / len(union), pair=pair, half=half)
    return out


def nearest(graphs, counters, sim):
    hits, chance = collections.defaultdict(list), collections.defaultdict(list)
    for i, g in enumerate(graphs):
        cands = [j for j, h in enumerate(graphs) if h["task"] != g["task"]]
        best = max(cands, key=lambda j: sim(counters[i], counters[j]))
        same = [j for j in cands if graphs[j]["run"] == g["run"]]
        hits[g["run"]].append(graphs[best]["run"] == g["run"])
        chance[g["run"]].append(len(same) / len(cands))
    return {m: (sum(h) / len(h), sum(chance[m]) / len(chance[m])) for m, h in hits.items()}


def report(graphs):
    for view, fn_ in (("ALL GRAPH EDGES", edge_transitions), ("CONSECUTIVE CHEMISTRY STEPS", chem_transitions)):
        for level in ("coarse", "fine"):
            cs = [fn_(g, level) for g in graphs]
            pm = per_model(graphs, cs)
            nn_set = nearest(graphs, cs, lambda a, b: jaccard(a, b))
            nn_w = nearest(graphs, cs, ruzicka)
            print(f"\n=== {view} | {level} ===")
            print(f"{'model':22s} |union| |inter|  IoU  pairwise  in>=half | NN(set)  NN(weighted)  chance")
            for m, r in pm.items():
                print(f"{m[:22]:22s} {r['union']:6d} {r['inter']:6d} {r['iou']:5.2f}  {r['pair']:7.2f}  {r['half']:7.2f} | {nn_set[m][0]:6.2f}  {nn_w[m][0]:11.2f}  {nn_set[m][1]:6.2f}")
            tot = lambda d: sum(v[0] for v in d.values()) / len(d)
            print(f"{'mean':22s} {'':27s} {'':18s} | {tot(nn_set):6.2f}  {tot(nn_w):11.2f}  {sum(v[1] for v in nn_set.values())/len(nn_set):6.2f}")


if __name__ == "__main__":
    report(json.load(open(sys.argv[1] if len(sys.argv) > 1 else "../data/analysis/graphs2.json")))


# ---- subgraph-level versions of the same tests (motifs of 3-6 chemistry steps; WL subtrees of the full graph) ----
def motif_sets(g, level):
    toks = [t for t, _, _ in rc.tokens(g, level)]
    return collections.Counter(p for p, _, _ in rc.windows(toks))


def wl_sets(g, level):
    import vendi as vd
    return vd.wl_features(g, level)


def report_subgraph(graphs):
    for name, fn in (("MOTIFS (3-6 chemistry steps, one wildcard)", motif_sets), ("WL SUBTREES (whole graph, depth 3)", wl_sets)):
        for level in ("coarse", "fine"):
            cs = [fn(g, level) for g in graphs]
            pm = per_model(graphs, cs)
            nn = nearest(graphs, cs, jaccard); nw = nearest(graphs, cs, ruzicka)
            print(f"\n=== {name} | {level} ===")
            print(f"{'model':22s} |union| |inter|  IoU  pairwise  in>=half | NN(set)  NN(weighted)  chance")
            for m, r in pm.items():
                print(f"{m[:22]:22s} {r['union']:6d} {r['inter']:6d} {r['iou']:5.2f}  {r['pair']:7.2f}  {r['half']:7.2f} | {nn[m][0]:6.2f}  {nw[m][0]:11.2f}  {nn[m][1]:6.2f}")
            print(f"{'mean':22s} {'':27s} {'':18s} | {sum(v[0] for v in nn.values())/len(nn):6.2f}  {sum(v[0] for v in nw.values())/len(nw):11.2f}")
