"""Sequential-pattern version of script recurrence (PrefixSpan-style) instead of fixed 3-6 step windows.

A SCRIPT of one model = a sequence of 3..MAXLEN steps that occurs, with at most MAXGAP-1 skipped steps between consecutive items, in
>= k distinct tasks of that model spanning >= 2 targets. Recurrence of a trajectory = share of its steps taking part in any
occurrence of any script. Baseline: steps shuffled within each trajectory (as for the window version). No pattern-length limit
other than MAXLEN; gaps allowed, unlike the contiguous windows.
Usage: ../data/.venv/bin/python recurrence_seq.py
"""
import collections, json, random, sys, time
sys.path.insert(0, ".")
import recurrence as rc

MAXLEN, MAXGAP, MINLEN = 6, 2, 3


def mine_model(seqs, tasks, k):
    """seqs: list of token lists for one model. Returns per-trajectory covered position sets."""
    targets = [rc.split_task(t) for t in tasks]
    covered = [set() for _ in seqs]

    def ok(trajs):
        return len({tasks[i] for i in trajs}) >= k and len({targets[i] for i in trajs}) >= 2

    # level 1: frequent items
    occ = collections.defaultdict(list)
    for ti, seq in enumerate(seqs):
        for p, tok in enumerate(seq):
            occ[tok].append((ti, (p,)))
    stack = [((tok,), embs) for tok, embs in occ.items() if ok({t for t, _ in embs})]
    while stack:
        pat, embs = stack.pop()
        if len(pat) >= MINLEN:
            for ti, pos in embs:
                covered[ti].update(pos)
        if len(pat) >= MAXLEN:
            continue
        nxt = collections.defaultdict(set)
        for ti, pos in embs:
            for q in range(pos[-1] + 1, min(len(seqs[ti]), pos[-1] + MAXGAP + 1)):
                nxt[seqs[ti][q]].add((ti, pos + (q,)))
        for tok, e in nxt.items():
            if ok({t for t, _ in e}):
                stack.append((pat + (tok,), list(e)))
    return covered


def recurrence(graphs, tokfn, k, perms=30, seed=1):
    by_model = collections.defaultdict(list)
    for g in graphs:
        by_model[g["run"]].append(g)
    rng = random.Random(seed)
    out = {}
    for m, gs in sorted(by_model.items()):
        seqs = [[t for t, _, _ in tokfn(g)] for g in gs]; tasks = [g["task"] for g in gs]
        cov = mine_model(seqs, tasks, k)
        obs = sum(len(c) / max(1, len(s)) for c, s in zip(cov, seqs)) / len(gs)
        null = []
        for _ in range(perms):
            sq = [rng.sample(s, len(s)) for s in seqs]
            cv = mine_model(sq, tasks, k)
            null.append(sum(len(c) / max(1, len(s)) for c, s in zip(cv, sq)) / len(gs))
        null.sort()
        out[m] = dict(observed=obs, baseline=sum(null) / len(null), p95=null[int(0.95 * len(null)) - 1])
    return out


if __name__ == "__main__":
    graphs = json.load(open("../data/analysis/graphs2.json"))
    res = {}
    for name, fn in (("chemistry steps", rc.tokens), ("whole graph", rc.tokens_whole)):
        t0 = time.time()
        res[name] = recurrence(graphs, fn, 3)
        print(f"\n=== {name}, k=3, gaps allowed (<= {MAXGAP-1} skipped), length {MINLEN}-{MAXLEN}  ({time.time()-t0:.0f}s) ===")
        for m, v in res[name].items():
            print(f"{m[:24]:24s} observed {v['observed']:.2f}  baseline {v['baseline']:.2f} (p95 {v['p95']:.2f})  excess {v['observed']-v['baseline']:+.2f} {'*' if v['observed']>v['p95'] else ' '}")
    json.dump(res, open("/private/tmp/claude-501/s/155447469044/scratchpad/dash/recurrence_seq_raw.json", "w"))
