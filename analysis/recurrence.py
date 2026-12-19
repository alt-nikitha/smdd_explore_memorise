"""Script recurrence (memorization axis) on schema-v2 graphs, with the objective-aware split.

Per trajectory the chemistry layer is a token sequence (errors and error-recovery decisions excluded):
  D:<intent>             a Decision
  H:<properties>         a Hypothesis (coarse: properties only; fine: properties+directions+source)
  E:<coarse edit class>  an Edit (fine adds the exact label)
  M:ok | M:issue         the outcome of a measured ADMET/Boltz call (fine lists the properties with issues)

A SCRIPT (per model) = a window of 3-6 consecutive tokens, with at most one wildcarded interior token, that occurs in
>= k distinct tasks spanning >= 2 targets. script recurrence of a trajectory = tokens covered by any script / tokens.

Objective-aware class of a script (the point of knowing each task's objective):
  independent : contains a Hypothesis token and, in at least one occurrence, that hypothesis targets NO property the task
                asked to change, hold, or constrain (objective + hold + hard-constraint properties) -> replayed regardless of the objective (memorization-leaning)
  driven      : every Hypothesis token, in every occurrence, targets an objective, hold or hard-constraint property
  edit        : no Hypothesis token but an Edit token (objective relevance not determinable)
  procedural  : neither (the generic evaluate/verify/commit scaffolding)

Baseline: intra-trajectory token shuffle (spec null c): shows how much "recurrence" token frequencies alone produce.
v0 limits: windows are contiguous token runs, not general subgraphs; one wildcard, no skips; labels provisional.
Usage: python3 recurrence.py [graphs2.json]
"""
import collections, json, random, re, sys

CHEM_EXCLUDED = {"I8"}
ARROW = {"up": "+", "down": "-", "hold": "="}


def split_task(task):
    m = re.match(r"^smdd_\d+_(.+)_(\d+)$", task)
    return m.group(1) if m else task


def tokens(g, level="coarse"):
    """[(token, kind, props)] for one graph."""
    by_call = collections.defaultdict(list)
    for n in g["nodes"]:
        by_call[n["call"]].append(n)
    out = []
    for call in sorted(by_call):
        nodes = by_call[call]
        obs = next(n for n in nodes if n["kind"] == "Observation")
        if obs["error"]:
            continue
        dec = next((n for n in nodes if n["kind"] == "Decision"), None)
        if dec is not None and dec["intent"] not in CHEM_EXCLUDED:
            tok = "D:" + dec["intent"]
            if level == "fine":
                tok += "|" + ",".join(sorted(dec["nodes_"]))
            out.append((tok, "D", frozenset()))
        hyp = next((n for n in nodes if n["kind"] == "Hypothesis"), None)
        if hyp is not None:
            props = frozenset(t["property"] for t in hyp["targets"])
            if level == "fine":
                body = ",".join(sorted(t["property"] + ARROW[t["direction"]] for t in hyp["targets"])) or "-"
                tok = f"H:{body}|{hyp['source'] or '-'}"
            else:
                tok = "H:" + (",".join(sorted(props)) or "-")
            out.append((tok, "H", props))
        for e in (n for n in nodes if n["kind"] == "Edit"):
            out.append(("E:" + e["coarse"] + (("|" + e["label"]) if level == "fine" else ""), "E", frozenset()))
        if obs.get("measured"):
            issues = obs.get("issues") or []
            out.append(("M:" + (",".join(issues) if (level == "fine" and issues) else ("issue" if issues else "ok")), "M", frozenset()))
    return out


def tokens_whole(g, level="coarse"):
    """Whole-graph version: every call, including errored calls and error recovery, with tool and observation tokens."""
    by_call = collections.defaultdict(list)
    for n in g["nodes"]:
        by_call[n["call"]].append(n)
    out = []
    for call in sorted(by_call):
        nodes = by_call[call]
        obs = next(n for n in nodes if n["kind"] == "Observation")
        act = next(n for n in nodes if n["kind"] == "Action")
        dec = next((n for n in nodes if n["kind"] == "Decision"), None)
        if dec is not None:
            out.append(("D:" + dec["intent"] + (("|" + ",".join(sorted(dec["nodes_"]))) if level == "fine" else ""), "D", frozenset()))
        hyp = next((n for n in nodes if n["kind"] == "Hypothesis"), None)
        if hyp is not None:
            props = frozenset(t["property"] for t in hyp["targets"])
            if level == "fine":
                body = ",".join(sorted(t["property"] + ARROW[t["direction"]] for t in hyp["targets"])) or "-"
                out.append((f"H:{body}|{hyp['source'] or '-'}", "H", props))
            else:
                out.append(("H:" + (",".join(sorted(props)) or "-"), "H", props))
        for e in (n for n in nodes if n["kind"] == "Edit"):
            out.append(("E:" + e["coarse"] + (("|" + e["label"]) if level == "fine" else ""), "E", frozenset()))
        out.append(("A:" + act["tool"], "A", frozenset()))
        issues = obs.get("issues") or []
        out.append(("O:" + (obs["error"] or ("issue" if issues else "ok")), "O", frozenset()))
    return out


def windows(toks, n_min=3, n_max=6):
    for n in range(n_min, n_max + 1):
        for i in range(0, len(toks) - n + 1):
            w = tuple(toks[i:i + n])
            yield w, i, n
            for j in range(1, n - 1):
                yield w[:j] + ("*",) + w[j + 1:], i, n


HARD_PROPS = {"similarity", "logp", "tpsa", "mw", "sa"}   # constraints present in every task


def objective_props(g):
    """Properties a hypothesis may legitimately target in this task: objectives, held properties, universal hard constraints."""
    return {o["prop"] for o in g["spec"]["objectives"]} | {h["prop"] for h in g["spec"]["holds"]} | HARD_PROPS


def mine(graphs, k, min_targets=2, level="coarse", seqs=None):
    """Scripts of one model -> {pattern: dict(tasks, targets, instances=[(graph_idx, start, n)])}."""
    seqs = seqs or [tokens(g, level) for g in graphs]
    inst = collections.defaultdict(list)
    for gi, seq in enumerate(seqs):
        seen = set()
        for pat, i, n in windows([t for t, _, _ in seq]):
            inst[pat].append((gi, i, n))
    scripts = {}
    for pat, ins in inst.items():
        tasks = {graphs[gi]["task"] for gi, _, _ in ins}
        targets = {split_task(t) for t in tasks}
        if len(tasks) >= k and len(targets) >= min_targets:
            scripts[pat] = dict(tasks=tasks, targets=targets, instances=ins)
    return scripts, seqs


def classify(pat, info, graphs, seqs):
    kinds = set()
    hyp_relevance = []
    for gi, i, n in info["instances"]:
        O = objective_props(graphs[gi])
        for tok, kind, props in seqs[gi][i:i + n]:
            kinds.add(kind)
            if kind == "H" and props:          # a hypothesis naming no property is neutral, not irrelevant
                hyp_relevance.append(bool(props & O))
    if hyp_relevance:
        return "driven" if all(hyp_relevance) else "independent"
    return "edit" if ("E" in kinds or "H" in kinds) else "procedural"


PRIORITY = ["independent", "driven", "edit", "procedural"]


def coverage(graphs, scripts, seqs, with_classes=True):
    """Per-graph (covered fraction, {class: covered fraction}) using priority assignment."""
    cls = {p: classify(p, s, graphs, seqs) for p, s in scripts.items()} if with_classes else {}
    cov = [dict() for _ in graphs]
    for pat, s in scripts.items():
        c = cls.get(pat, "procedural")
        for gi, i, n in s["instances"]:
            for t in range(i, i + n):
                cur = cov[gi].get(t)
                if cur is None or PRIORITY.index(c) < PRIORITY.index(cur):
                    cov[gi][t] = c
    res = []
    for gi, seq in enumerate(seqs):
        n = max(1, len(seq))
        by = collections.Counter(cov[gi].values())
        res.append((len(cov[gi]) / n, {c: by[c] / n for c in PRIORITY}))
    return res, cls


def shuffled(seqs, rng):
    out = []
    for seq in seqs:
        s = list(seq)
        rng.shuffle(s)
        out.append(s)
    return out


def run(graphs, ks=(2, 3, 4), level="coarse", perms=100, seed=1, tokfn=None):
    tokfn = tokfn or tokens
    by_model = collections.defaultdict(list)
    for g in graphs:
        by_model[g["run"]].append(g)
    table = {}
    for model, gs in sorted(by_model.items()):
        base_seqs = [tokfn(g, level) for g in gs]
        for k in ks:
            scripts, seqs = mine(gs, k, level=level, seqs=base_seqs)
            res, cls = coverage(gs, scripts, seqs)
            obs = sum(r[0] for r in res) / len(res)
            brk = {c: sum(r[1][c] for r in res) / len(res) for c in PRIORITY}
            rng = random.Random(seed)
            null = []
            for _ in range(perms):
                sq = shuffled(base_seqs, rng)
                sc, _ = mine(gs, k, level=level, seqs=sq)
                r2, _ = coverage(gs, sc, sq, with_classes=False)
                null.append(sum(r[0] for r in r2) / len(r2))
            null.sort()
            table[(model, k)] = dict(n=len(gs), scripts=len(scripts), observed=obs, breakdown=brk,
                                     null_mean=sum(null) / len(null), null_p95=null[int(0.95 * len(null)) - 1])
    return table


def top_scripts(graphs, model, k, level="coarse", want="independent", top=6):
    gs = [g for g in graphs if g["run"] == model]
    scripts, seqs = mine(gs, k, level=level)
    out = []
    for pat, s in scripts.items():
        if classify(pat, s, graphs=gs, seqs=seqs) == want:
            out.append((len(s["tasks"]), len(pat), pat, sorted(t[9:] for t in s["tasks"])))
    return sorted(out, key=lambda x: (-x[0], -x[1]))[:top]


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "../data/analysis/graphs2.json"
    graphs = json.load(open(path))
    for level in ("coarse", "fine"):
        print(f"\n=== {level} level  (observed recurrence vs token-shuffle null; breakdown of observed) ===")
        t = run(graphs, level=level)
        for (model, k), r in t.items():
            b = r["breakdown"]
            print(f"{model[:22]:22s} k={k} scripts={r['scripts']:5d} observed={r['observed']:.2f} null={r['null_mean']:.2f} (p95 {r['null_p95']:.2f}) "
                  f"| indep {b['independent']:.2f} driven {b['driven']:.2f} edit {b['edit']:.2f} proc {b['procedural']:.2f}")
