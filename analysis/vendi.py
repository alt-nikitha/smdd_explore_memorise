"""Pairwise trajectory similarity and Vendi scores (metrics 2 and 3).

Vendi score of a similarity matrix K (K_ii = 1): exp(entropy of the eigenvalues of K/n) = the effective number of distinct items.
  1 = all items identical, n = all items completely different.

(2) SUBGRAPH similarity between every two trajectories:
    * Weisfeiler-Lehman kernel on the typed graph (h rounds, in- and out-neighbours with edge types), cosine-normalised;
    * transition-set Jaccard (the metric-1 similarity), which is also a valid kernel.
    Vendi per model uses that model's block of the matrix; also reported: all trajectories pooled, and per task across models
    (how different are the models on the SAME problem -> a task-conditioned reference).
(3) NODE similarity between every two nodes of a model:
    * graded kernel = cosine of a multi-hot attribute vector (kind, intent, finer nodes, targeted properties, directions, source,
      edit class, measurement property+status, observation outcome, tool);
    * one-hot kernel (identical typed label = 1, else 0); its Vendi equals exp(Shannon entropy) of the label distribution.
    Node counts differ by model, so Vendi is also reported on size-matched random subsamples.

Usage: ../data/.venv/bin/python vendi.py   (writes data/analysis/pairwise_similarity.json)
Labels provisional; 5 trajectories per model at the current scope, so within-model trajectory Vendi lies between 1 and 5.
"""
import collections, hashlib, itertools, json, random, sys
import numpy as np

sys.path.insert(0, ".")
import similarity as sim

H_ROUNDS = 3


def vendi(K):
    n = K.shape[0]
    w = np.linalg.eigvalsh(K / n)
    w = w[w > 1e-12]
    return float(np.exp(-(w * np.log(w)).sum()))


# ---------------- WL subgraph kernel ----------------
def wl_features(g, level, h=H_ROUNDS):
    lab = {n["id"]: sim.label(n, level) for n in g["nodes"]}
    outs, ins = collections.defaultdict(list), collections.defaultdict(list)
    for e in g["edges"]:
        outs[e["s"]].append((e["type"], e["t"]))
        ins[e["t"]].append((e["type"], e["s"]))
    feats = collections.Counter(lab.values())
    for _ in range(h):
        new = {}
        for nid, l in lab.items():
            o = sorted(t + ">" + lab[x] for t, x in outs[nid])
            i = sorted(t + "<" + lab[x] for t, x in ins[nid])
            new[nid] = hashlib.md5((l + "|" + ",".join(o) + "|" + ",".join(i)).encode()).hexdigest()[:12]
        lab = new
        feats.update(lab.values())
    return feats


def cosine_matrix(counters):
    keys = {k: i for i, k in enumerate(sorted(set().union(*counters)))}
    X = np.zeros((len(counters), len(keys)))
    for r, c in enumerate(counters):
        for k, v in c.items():
            X[r, keys[k]] = v
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    return X @ X.T


def jaccard_matrix(sets):
    n = len(sets)
    K = np.eye(n)
    for i, j in itertools.combinations(range(n), 2):
        K[i, j] = K[j, i] = sim.jaccard(sets[i], sets[j])
    return K


# ---------------- node kernel ----------------
def node_attrs(n):
    k = n["kind"]
    a = ["kind=" + k]
    if k == "Decision":
        a += ["intent=" + n["intent"]] + ["move=" + m for m in n["nodes_"]]
    elif k == "Hypothesis":
        a += ["tp=" + t["property"] for t in n["targets"]] + ["dir=" + t["direction"] for t in n["targets"]] + ["src=" + (n["source"] or "-")]
    elif k == "Action":
        a += ["tool=" + n["tool"]]
    elif k == "Observation":
        a += ["obs=" + (n["error"] or ("issue" if n.get("issues") else "ok"))]
    elif k == "Measurement":
        a += ["mprop=" + n["prop"], "mstat=" + n["status"], "mrole=" + n["role"]]
    elif k == "Edit":
        a += ["edit=" + n["coarse"]]
    return a


def node_matrix(graphs, vocab):
    rows = []
    for g in graphs:
        for n in g["nodes"]:
            rows.append(node_attrs(n))
    X = np.zeros((len(rows), len(vocab)))
    for r, attrs in enumerate(rows):
        for a in attrs:
            X[r, vocab[a]] = 1.0
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    return X, rows


def vendi_from_features(X):
    """Vendi of the linear (cosine) kernel XX^T without building it: same non-zero eigenvalues as X^T X / n."""
    n = X.shape[0]
    w = np.linalg.eigvalsh(X.T @ X / n)
    w = w[w > 1e-12]
    return float(np.exp(-(w * np.log(w)).sum()))


def onehot_vendi(labels):
    c = collections.Counter(labels)
    p = np.array(list(c.values()), float) / sum(c.values())
    return float(np.exp(-(p * np.log(p)).sum()))


def main():
    graphs = json.load(open("../data/analysis/graphs2.json"))
    models = sorted({g["run"] for g in graphs})
    tasks = sorted({g["task"] for g in graphs})
    idx = {m: [i for i, g in enumerate(graphs) if g["run"] == m] for m in models}
    out = {"models": models, "trajectories": [(g["run"], g["task"]) for g in graphs]}

    print("=== (2) SUBGRAPH similarity: pairwise between every two trajectories ===")
    for level in ("coarse", "fine"):
        mats = {"WL": cosine_matrix([wl_features(g, level) for g in graphs]),
                "transition-Jaccard": jaccard_matrix([set(sim.edge_transitions(g, level)) for g in graphs])}
        for name, K in mats.items():
            out[f"matrix_{name}_{level}"] = K.round(4).tolist()
            within, between = [], []
            for i, j in itertools.combinations(range(len(graphs)), 2):
                if graphs[i]["task"] == graphs[j]["task"]:
                    continue
                (within if graphs[i]["run"] == graphs[j]["run"] else between).append(K[i, j])
            print(f"\n--- {name} | {level} ---  mean similarity, different tasks: same model {np.mean(within):.3f} vs other models {np.mean(between):.3f}")
            print(f"{'model':24s} Vendi over its 5 trajectories (1 = identical, 5 = all different)")
            for m in models:
                sub = K[np.ix_(idx[m], idx[m])]
                print(f"{m[:24]:24s} {vendi(sub):.2f}")
            pt = [vendi(K[np.ix_([i for i, g in enumerate(graphs) if g["task"] == t], [i for i, g in enumerate(graphs) if g["task"] == t])]) for t in tasks]
            print(f"{'(per task, 7 models)':24s} mean {np.mean(pt):.2f} of 7;   all 35 pooled: {vendi(K):.2f} of 35")

    print("\n=== (3) NODE similarity: pairwise between every two nodes of a model ===")
    vocab = {a: i for i, a in enumerate(sorted({a for g in graphs for n in g["nodes"] for a in node_attrs(n)}))}
    print(f"{'model':24s} nodes  graded-kernel Vendi  (size-matched, 300 nodes x20)  one-hot Vendi (= distinct typed labels, evenness-weighted)")
    rng = random.Random(3)
    for m in models:
        gs = [graphs[i] for i in idx[m]]
        X, rows = node_matrix(gs, vocab)
        full = vendi_from_features(X)
        sub = np.mean([vendi_from_features(X[rng.sample(range(len(X)), 300)]) for _ in range(20)])
        oh = onehot_vendi([sim.label(n, "coarse") for g in gs for n in g["nodes"]])
        out[f"node_vendi_{m}"] = dict(n=len(X), graded=full, graded_300=float(sub), onehot=oh)
        print(f"{m[:24]:24s} {len(X):5d}  {full:8.2f}            {sub:8.2f}                    {oh:8.2f}")
    json.dump(out, open("../data/analysis/pairwise_similarity.json", "w"))


if __name__ == "__main__":
    main()
