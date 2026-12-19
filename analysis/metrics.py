"""Script recurrence and adaptation (spec A3/A4) over trajectory graphs.

Input : graphs.json from build_graphs.py (list of {run, task, status, nodes, edges})
Labels are provisional (model labeller, no human check); dependency edges are the token-reuse heuristic.

v0 simplifications (documented, to be tightened):
  * motifs are matched as contiguous windows of the chemistry-layer node sequence (3-6 nodes), not general subgraphs;
  * tolerance is one wildcarded INTERIOR node (substitution); skips are not yet tolerated;
  * adaptation uses only dependency edges out of task-level-feedback Observations (heuristic edges), and reports a
    sensitivity variant that falls back to the next Decision when no dependency edge exists.
"""
import collections, json, re

CHEM_INTENTS_EXCLUDED = {8}          # mechanical-error recovery stays out of the chemistry layer
RESPONSIVE_MOVES = {"B2", "B8", "B9", "C3"}   # choose edit site, pivot, rule out edit class, diagnose a failure


def split_task(task):
    m = re.match(r"^smdd_\d+_(.+)_(\d+)$", task)
    return (m.group(1), int(m.group(2))) if m else (task, -1)


# ---------------- chemistry layer ----------------
def chem_sequence(g, level="coarse"):
    """Ordered chemistry-layer tokens: [(token, node_ids)]. Skips error calls and error-recovery decisions."""
    by_call = collections.defaultdict(list)
    for n in g["nodes"]:
        by_call[n["call"]].append(n)
    seq = []
    for call in sorted(by_call):
        nodes = by_call[call]
        obs = next((n for n in nodes if n["kind"] == "Observation"), None)
        if obs is not None and obs["error"]:
            continue
        for n in nodes:
            if n["kind"] == "Decision" and n["intent"] not in CHEM_INTENTS_EXCLUDED:
                tok = f"D{n['intent']}"
                if level == "fine":
                    tok += "|" + ",".join(sorted(n["moves"])) + "|" + (n["source"] or "-")
                seq.append((tok, [n["id"]]))
        for n in nodes:
            if n["kind"] == "Edit":
                tok = f"E:{n['coarse']}"
                if level == "fine":
                    tok += "|" + n["label"]
                seq.append((tok, [n["id"]]))
        for n in nodes:
            if n["kind"] == "Action" and n["tool"] in ("predict_admet", "predict_boltz"):
                seq.append(("A:" + n["tool"].split("_")[1], [n["id"]]))
                if obs is not None:
                    seq.append(("O:fb" if obs["feedback"] else "O:-", [obs["id"]]))
    return seq


# ---------------- script mining ----------------
def windows(tokens, n_min=3, n_max=6):
    """Yield (pattern, start, n) for exact windows and windows with one interior wildcard."""
    for n in range(n_min, n_max + 1):
        for i in range(0, len(tokens) - n + 1):
            w = tuple(tokens[i:i + n])
            yield w, i, n
            for j in range(1, n - 1):
                yield w[:j] + ("*",) + w[j + 1:], i, n


def mine_scripts(graphs, k, min_targets=2, level="coarse"):
    """Scripts of ONE model: patterns present in >= k distinct tasks spanning >= min_targets targets."""
    support = collections.defaultdict(lambda: (set(), set()))
    seqs = []
    for g in graphs:
        toks = [t for t, _ in chem_sequence(g, level)]
        seqs.append(toks)
        target, _ = split_task(g["task"])
        seen = set()
        for pat, _, _ in windows(toks):
            if pat not in seen:
                seen.add(pat)
                support[pat][0].add(g["task"])
                support[pat][1].add(target)
    scripts = {p for p, (tasks, targets) in support.items() if len(tasks) >= k and len(targets) >= min_targets}
    diversity = {p: (len(support[p][0]), len(support[p][1])) for p in scripts}
    return scripts, diversity


def script_coverage(g, scripts, level="coarse"):
    """(script nodes, chemistry nodes) for one trajectory."""
    seq = chem_sequence(g, level)
    toks = [t for t, _ in seq]
    covered = set()
    for pat, i, n in windows(toks):
        if pat in scripts:
            covered.update(range(i, i + n))
    return len(covered), len(toks)


# ---------------- adaptation ----------------
def adaptation(g, fallback_next=False):
    """(responsive feedback events, feedback events). Edge sources: dependency edges out of feedback Observations."""
    N = {n["id"]: n for n in g["nodes"]}
    out = collections.defaultdict(list)
    for e in g["edges"]:
        if e["type"] == "dependency":
            out[e["s"]].append(e["t"])
    proposes = collections.defaultdict(list)
    for e in g["edges"]:
        if e["type"] == "proposes":
            proposes[e["s"]].append(e["t"])
    decisions = sorted((n for n in g["nodes"] if n["kind"] == "Decision"), key=lambda n: n["call"])
    seen_edits, edit_order = set(), []
    for n in sorted((n for n in g["nodes"] if n["kind"] == "Edit"), key=lambda n: n["call"]):
        edit_order.append(n)
    def new_edit_after(dec, obs_call):
        """Does this decision lead to an edit whose exact label was not tried before the observation?"""
        tried = {e["label"] for e in edit_order if e["call"] <= obs_call}
        return any(N[t]["label"] not in tried for t in proposes.get(dec["id"], []))
    events = responsive = 0
    for o in (n for n in g["nodes"] if n["kind"] == "Observation" and n["feedback"] and not n["error"]):
        events += 1
        targets = [N[t] for t in out.get(o["id"], []) if N[t]["kind"] == "Decision"]
        if not targets and fallback_next:
            targets = [d for d in decisions if d["call"] > o["call"]][:1]
        for d in targets:
            if d["intent"] == 8:
                continue
            if set(d["moves"]) & RESPONSIVE_MOVES or new_edit_after(d, o["call"]):
                responsive += 1
                break
    return responsive, events


# ---------------- reporting ----------------
def summarize(graphs, k, min_targets=2, level="coarse"):
    by_model = collections.defaultdict(list)
    for g in graphs:
        by_model[g["run"]].append(g)
    out = {}
    for run, gs in by_model.items():
        scripts, div = mine_scripts(gs, k, min_targets, level)
        rec, ad, ad_fb = [], [], []
        for g in gs:
            s, c = script_coverage(g, scripts, level)
            if c:
                rec.append(s / c)
            r, e = adaptation(g)
            if e:
                ad.append(r / e)
            r2, e2 = adaptation(g, fallback_next=True)
            if e2:
                ad_fb.append(r2 / e2)
        mean = lambda x: sum(x) / len(x) if x else float("nan")
        out[run] = dict(n=len(gs), scripts=len(scripts), recurrence=mean(rec), adaptation=mean(ad),
                        adaptation_fallback=mean(ad_fb), undefined_adaptation=len(gs) - len(ad))
    return out


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "../data/analysis/graphs.json"
    k = int(sys.argv[sys.argv.index("--k") + 1]) if "--k" in sys.argv else 10
    graphs = json.load(open(path))
    for run, r in sorted(summarize(graphs, k).items()):
        print(f"{run:26s} n={r['n']:3d} scripts={r['scripts']:5d} recurrence={r['recurrence']:.2f} "
              f"adaptation={r['adaptation']:.2f} (fallback {r['adaptation_fallback']:.2f}) undefined={r['undefined_adaptation']}")


# ---------------- adaptation v2 (schema v2: Measurement -> next Hypothesis) ----------------
def adaptation_v2(g):
    """(strict responsive, loose responsive, feedback events with a next hypothesis, events with none).
    Event = an ADMET/Boltz call with >= 1 issue (objective near/wrong, hold broken, hard constraint violated).
    Strict responsive = the next hypothesis targets one of the call's issue properties.
    Loose also counts a hypothesis whose moves include edit-site / pivot / rule-out / diagnose."""
    strict = loose = events = orphan = 0
    for e in g["edges"]:
        if e["type"] == "feedback":
            events += 1
            strict += bool(e["strict"])
            loose += bool(e["loose"])
    for n in g["nodes"]:
        if n["kind"] == "Observation" and n.get("feedback") == "no_next_hypothesis":
            orphan += 1
    return strict, loose, events, orphan
