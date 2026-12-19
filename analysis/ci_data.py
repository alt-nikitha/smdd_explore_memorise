"""95% intervals for the deck's plots, by resampling the five trajectories of each model (B = 5000; Vendi B = 2000).
adaptation: bootstrap of pooled ratio responsive/events; recurrence: bootstrap of the mean per-trajectory share, CONDITIONAL on the scripts
mined from all five (scripts are not re-mined); fingerprinting: Wilson interval for k hits of 5; Vendi: basic (reverse-percentile) bootstrap.
Intervals from five trajectories are wide and approximate. Output: ci.json (lo/hi per model, per series)."""
import collections, json, math, random, sys
import numpy as np
sys.path.insert(0, ".")
import metrics as m, recurrence_wl as rw, similarity as sim, vendi as vd

D = "/private/tmp/claude-501/s/155447469044/scratchpad/dash/"
short = {"claude_sonnet_46_med": "Claude Sonnet 4.6", "deepseek_v32_full": "DeepSeek V3.2", "gemini_31_pro_med_full": "Gemini 3.1 Pro",
         "gpt_54_med_full": "GPT-5.4", "kimi_k25_thinking_full": "Kimi K2.5", "minimax_m27": "MiniMax M2.7", "qwen35_397B_A17B": "Qwen 3.5"}
g = json.load(open("../data/analysis/graphs2.json")); models = sorted(short)
idx = {mm: [i for i, x in enumerate(g) if x["run"] == mm] for mm in models}
rng = np.random.default_rng(1)
out = {}


def boot_mean(vals, B=5000):
    v = np.array(vals); s = rng.choice(len(v), (B, len(v))); b = v[s].mean(axis=1); return np.percentile(b, [2.5, 97.5])


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0, (c - h) / d), min(1, (c + h) / d)


# adaptation
ad = {"strict": {}, "loose": {}}
for mm in models:
    rows = [m.adaptation_v2(g[i]) for i in idx[mm]]          # (strict, loose, events, orphan)
    for key, col in (("strict", 0), ("loose", 1)):
        est = sum(r[col] for r in rows) / sum(r[2] for r in rows); vals = []
        for _ in range(5000):
            s = rng.integers(0, len(rows), len(rows)); e = sum(rows[j][2] for j in s)
            if e: vals.append(sum(rows[j][col] for j in s) / e)
        ad[key][short[mm]] = [est, *np.percentile(vals, [2.5, 97.5]).tolist()]
out["adaptation"] = ad

# recurrence, depth 1, k=3, per-trajectory shares
Wraw = json.load(open(D + "recurrence_wl_raw.json"))["whole"]; Craw = json.load(open(D + "recurrence_wl_chem_raw.json"))
rec = {}
for scope, raw in (("whole", Wraw), ("chem", Craw)):
    gs = [rw.scope_graph(x, scope) for x in g]
    sg = [rw.sigs(x, {n["id"]: sim.label(n, "coarse") for n in x["nodes"]}, *rw.prep(x)) for x in gs]
    cov = rw.coverage(gs, sg, 1, 3)
    rec[scope] = {}
    for mm in models:
        v = [cov[i] for i in idx[mm]]; lo, hi = boot_mean(v)
        rec[scope][short[mm]] = dict(est=float(np.mean(v)), lo=float(lo), hi=float(hi), base=raw[f"{mm}|1|3"]["baseline"], p95=raw[f"{mm}|1|3"]["p95"])
out["recurrence"] = rec

# fingerprinting hits (same three variants as the deck) -> Wilson
import copy
def hidden(x):
    x = copy.deepcopy(x)
    for n in x["nodes"]:
        if n["kind"] == "Observation" and n["error"]: n["error"] = "error"
    return x
fp = {}
for name, gv in (("full_coarse", g), ("whole_coarse", [hidden(x) for x in g]), ("chem_coarse", [rw.scope_graph(x, "chem") for x in g])):
    feats = [vd.wl_features(x, "coarse") for x in gv]; hit = {}
    for i, x in enumerate(g):
        cands = [j for j in range(len(g)) if g[j]["task"] != x["task"]]
        best = max(cands, key=lambda j: sim.jaccard(feats[i], feats[j])); hit.setdefault(x["run"], []).append(g[best]["run"] == x["run"])
    fp[name] = {short[mm]: [sum(hit[mm]) / 5, *wilson(sum(hit[mm]), 5)] for mm in models}
out["fingerprint"] = fp

# Vendi: leave-one-out jackknife on the normalised score (Vendi / number of items), t interval with 4 degrees of freedom
vv = {}
for level in ("coarse", "fine"):
    K = vd.cosine_matrix([vd.wl_features(x, level) for x in g]); vv[level] = {}
    for mm in models:
        ix = idx[mm]; n = len(ix); est = vd.vendi(K[np.ix_(ix, ix)]) / n
        loo = [vd.vendi(K[np.ix_([j for j in ix if j != i], [j for j in ix if j != i])]) / (n - 1) for i in ix]
        pseudo = np.array([n * est - (n - 1) * t for t in loo]); mean = pseudo.mean(); se = pseudo.std(ddof=1) / math.sqrt(n)
        vv[level][short[mm]] = [est * n, float(max(1, (mean - 2.776 * se) * n)), float(min(n, (mean + 2.776 * se) * n))]
out["vendi"] = vv
json.dump(out, open(D + "ci.json", "w"), indent=1)
for k, v in out.items():
    print(k)
    if k in ("adaptation", "fingerprint", "vendi"):
        for kk, vvv in v.items():
            print("  ", kk, {a: [round(x, 2) for x in b] for a, b in list(vvv.items())[:3]}, "...")
    else:
        for kk, vvv in v.items(): print("  ", kk, {a: (round(b["est"], 2), round(b["lo"], 2), round(b["hi"], 2)) for a, b in list(vvv.items())[:3]}, "...")
