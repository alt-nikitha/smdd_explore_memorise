"""Episodes: self-contained iterations of the optimisation loop, as the unit for scripts.

An EPISODE starts at a Hypothesis node (a decision that proposes an edit with a stated target) and runs to the next Hypothesis.
It holds: the hypothesis (targeted properties), the edit(s) proposed in it (coarse class), and the outcome of the measured calls
(none / ok / issue). Calls before the first hypothesis are setup and are not episodes. Errors and their recovery stay inside the episode
they interrupt. Type (coarse) = (targeted properties, set of edit classes, outcome).
Recurrence = share of a model's episodes whose type occurs in >= k tasks across >= 2 targets. Baseline: the three components are
permuted independently among the episodes of each trajectory (tests whether the COMBINATION recurs beyond its parts).
Also: 2-episode chains (scripts of episodes), and fingerprinting from episode-type sets.
Usage: ../data/.venv/bin/python episodes.py
"""
import collections, json, random, sys
import numpy as np
sys.path.insert(0, ".")
import recurrence as rc, similarity as sim


def episodes(g):
    nodes = g["nodes"]
    hyps = sorted((n for n in nodes if n["kind"] == "Hypothesis"), key=lambda n: n["call"])
    obs = {n["call"]: n for n in nodes if n["kind"] == "Observation"}
    out = []
    for i, h in enumerate(hyps):
        lo, hi = h["call"], (hyps[i + 1]["call"] if i + 1 < len(hyps) else 10 ** 9)
        edits = sorted({n["coarse"] for n in nodes if n["kind"] == "Edit" and lo <= n["call"] < hi})
        meas = [obs[c] for c in obs if lo <= c < hi and obs[c].get("measured")]
        outcome = "none" if not meas else ("issue" if any(o.get("issues") for o in meas) else "ok")
        props = ",".join(sorted({t["property"] for t in h["targets"]})) or "-"
        out.append((props, ",".join(edits) or "none", outcome))
    return out


def supported(types_by_traj, tasks, k):
    sup = collections.defaultdict(lambda: (set(), set()))
    for i, ts in enumerate(types_by_traj):
        for t in set(ts):
            sup[t][0].add(tasks[i]); sup[t][1].add(rc.split_task(tasks[i]))
    return {t for t, (a, b) in sup.items() if len(a) >= k and len(b) >= 2}


def share(types_by_traj, tasks, k):
    s = supported(types_by_traj, tasks, k)
    v = [sum(t in s for t in ts) / len(ts) for ts in types_by_traj if ts]
    return sum(v) / len(v), s


def chains(eps, n=2):
    return [tuple(eps[i:i + n]) for i in range(len(eps) - n + 1)]


def permute_components(eps, rng):
    cols = [list(c) for c in zip(*eps)]
    for c in cols: rng.shuffle(c)
    return list(zip(*cols))


if __name__ == "__main__":
    graphs = json.load(open("../data/analysis/graphs2.json"))
    models = sorted({g["run"] for g in graphs}); tasks_all = [g["task"] for g in graphs]
    E = [episodes(g) for g in graphs]
    print(f"episodes: {sum(map(len, E))} in {len(E)} trajectories; per trajectory min/median/max = {min(map(len,E))}/{int(np.median(list(map(len,E))))}/{max(map(len,E))}")
    allt = collections.Counter(t for e in E for t in e)
    print(f"distinct episode types: {len(allt)}; types seen once: {sum(1 for v in allt.values() if v==1)}; top 6: {allt.most_common(6)}")
    print("\nepisodes per model:", {m[:6]: sum(len(E[i]) for i, g in enumerate(graphs) if g['run'] == m) for m in models})
    rng = random.Random(1)
    for k in (3, 4):
        print(f"\n=== recurrence of episode types, k={k} (share of episodes whose type is in >= {k} tasks, >= 2 targets) ===")
        print(f"{'model':24s} episodes types  observed baseline (p95) excess | 2-chains observed baseline excess")
        for m in models:
            ix = [i for i, g in enumerate(graphs) if g["run"] == m]; tk = [tasks_all[i] for i in ix]; es = [E[i] for i in ix]
            ob, _ = share(es, tk, k)
            null = []; nullc = []
            for _ in range(100):
                pe = [permute_components(e, rng) if e else e for e in es]
                null.append(share(pe, tk, k)[0]); nullc.append(share([chains(e) for e in pe], tk, k)[0])
            null.sort(); nullc.sort()
            obc, _ = share([chains(e) for e in es], tk, k)
            print(f"{m[:24]:24s} {sum(map(len,es)):7d} {len({t for e in es for t in e}):5d}  {ob:.2f}    {np.mean(null):.2f} ({null[94]:.2f})  {ob-np.mean(null):+.2f} {'*' if ob>null[94] else ' '} |   {obc:.2f}     {np.mean(nullc):.2f}   {obc-np.mean(nullc):+.2f} {'*' if obc>nullc[94] else ' '}")
    # what recurs
    print("\n=== most recurrent episode types across ALL models (tasks supporting, of 5) ===")
    sup = collections.defaultdict(set)
    for i, e in enumerate(E):
        for t in set(e): sup[t].add(tasks_all[i])
    mm = collections.defaultdict(set)
    for i, e in enumerate(E):
        for t in set(e): mm[t].add(graphs[i]["run"])
    for t, n in sorted(((t, len(s)) for t, s in sup.items()), key=lambda x: -x[1])[:8]:
        print(f"  {n} tasks, {len(mm[t])} models: hypothesis[{t[0]}] edit[{t[1]}] outcome[{t[2]}]")
    # fingerprinting from episode-type sets
    hit = collections.defaultdict(list)
    sets = [set(e) for e in E]
    for i, g in enumerate(graphs):
        cands = [j for j in range(len(graphs)) if tasks_all[j] != tasks_all[i]]
        best = max(cands, key=lambda j: sim.jaccard(sets[i], sets[j])); hit[g["run"]].append(graphs[best]["run"] == g["run"])
    print("\nfingerprinting from episode-type sets (nearest other-task trajectory same model):", round(sum(sum(v) / len(v) for v in hit.values()) / 7, 2),
          {m[:6]: round(sum(v) / len(v), 1) for m, v in hit.items()}, "| chance 0.14")
