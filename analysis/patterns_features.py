"""Fingerprinting and trajectory Vendi from DISCOVERED patterns (gapped step sequences mined over all trajectories pooled, no model labels).

Patterns: sequences of 3-6 steps, <= 1 skipped step between consecutive items, present in >= K tasks spanning >= 2 targets (pooled over models).
Each trajectory -> set of patterns it contains. Fingerprinting: nearest other-task trajectory by Jaccard of pattern sets; Vendi: cosine of
binary pattern vectors. Control: the same with steps shuffled within each trajectory (should fall to chance).
Usage: ../data/.venv/bin/python patterns_features.py
"""
import collections, json, random, sys
import numpy as np
sys.path.insert(0, ".")
import recurrence as rc, similarity as sim, vendi as vd

MAXLEN, MAXGAP, MINLEN, K = 6, 2, 3, 3


def mine_sets(seqs, tasks):
    targets = [rc.split_task(t) for t in tasks]
    ok = lambda ts: len({tasks[i] for i in ts}) >= K and len({targets[i] for i in ts}) >= 2
    occ = collections.defaultdict(set)
    for ti, seq in enumerate(seqs):
        for p, tok in enumerate(seq): occ[tok].add((ti, p))
    stack = [((tok,), e) for tok, e in occ.items() if ok({t for t, _ in e})]
    has = [set() for _ in seqs]
    while stack:
        pat, ends = stack.pop()
        if len(pat) >= MINLEN:
            for ti in {t for t, _ in ends}: has[ti].add(pat)
        if len(pat) >= MAXLEN: continue
        nxt = collections.defaultdict(set)
        for ti, p in ends:
            for q in range(p + 1, min(len(seqs[ti]), p + MAXGAP + 1)): nxt[seqs[ti][q]].add((ti, q))
        for tok, e in nxt.items():
            if ok({t for t, _ in e}): stack.append((pat + (tok,), e))
    return has


def evaluate(graphs, seqs):
    tasks = [g["task"] for g in graphs]
    has = mine_sets(seqs, tasks)
    n_pat = len(set().union(*has))
    hit = collections.defaultdict(list)
    for i, g in enumerate(graphs):
        cands = [j for j in range(len(graphs)) if tasks[j] != tasks[i]]
        best = max(cands, key=lambda j: sim.jaccard(has[i], has[j]))
        hit[g["run"]].append(graphs[best]["run"] == g["run"])
    acc = {m: sum(v) / len(v) for m, v in hit.items()}
    vocab = {p: i for i, p in enumerate(sorted(set().union(*has), key=str))}
    X = np.zeros((len(graphs), len(vocab)))
    for i, s in enumerate(has):
        for p in s: X[i, vocab[p]] = 1
    X /= np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-9)
    Kmat = X @ X.T
    idx = collections.defaultdict(list)
    for i, g in enumerate(graphs): idx[g["run"]].append(i)
    V = {m: vd.vendi(Kmat[np.ix_(ix, ix)]) for m, ix in idx.items()}
    return n_pat, acc, V


if __name__ == "__main__":
    graphs = json.load(open("../data/analysis/graphs2.json"))
    models = sorted({g["run"] for g in graphs})
    idx = {m: [i for i, g in enumerate(graphs) if g["run"] == m] for m in models}
    Kwl = vd.cosine_matrix([vd.wl_features(x, "coarse") for x in graphs]); wl = {m: vd.vendi(Kwl[np.ix_(idx[m], idx[m])]) for m in models}
    rank = lambda a: np.argsort(np.argsort(a)).astype(float)
    out = {}
    for name, fn in (("chemistry steps", rc.tokens), ("whole graph", rc.tokens_whole)):
        seqs = [[t for t, _, _ in fn(g)] for g in graphs]
        n, acc, V = evaluate(graphs, seqs)
        rng = random.Random(1); ctrl = []
        for _ in range(10):
            _, a2, _ = evaluate(graphs, [rng.sample(s, len(s)) for s in seqs]); ctrl.append(sum(a2.values()) / 7)
        r = float(np.corrcoef(rank([V[m] for m in models]), rank([wl[m] for m in models]))[0, 1])
        out[name] = dict(patterns=n, accuracy=acc, vendi=V, control=ctrl)
        print(f"\n=== {name}: {n} pooled patterns ===")
        print(f"fingerprinting accuracy (mean over models): {sum(acc.values())/7:.2f}   chance 0.14   shuffled-step control: {np.mean(ctrl):.2f} (range {min(ctrl):.2f}-{max(ctrl):.2f})")
        print("per model:", {m[:6]: round(a, 1) for m, a in acc.items()})
        print("trajectory Vendi from patterns:", {m[:6]: round(v, 2) for m, v in V.items()}, f"| rank corr with WL Vendi {r:+.2f}")
    json.dump(out, open("/private/tmp/claude-501/s/155447469044/scratchpad/dash/patterns_features_raw.json", "w"), default=float)
