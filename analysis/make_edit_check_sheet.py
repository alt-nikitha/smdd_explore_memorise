"""Build the 100-edit hand-check sheet for the coarse-class accuracy gate (>= 90%).

Run after edits_v2.py:  ../data/.venv/bin/python make_edit_check_sheet.py
Stratified across models (runs) and targets; ensures MCS-fallback and multi-site edits are represented.
Output: data/analysis/edit_check_sheet.csv  (fill `correct` with y/n and `true_class` when wrong)
"""
import collections, csv, os, random, re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data", "analysis")
random.seed(7)
N = 100

rows = [r for r in csv.DictReader(open(f"{OUT}/edits_v2.csv"))
        if r["kind"] == "new" and r["coarse"] not in ("no_edit", "unknown") and r["parent"]]
for r in rows:
    r["target"] = re.sub(r"^smdd_\d+_|_\d+$", "", r["task"])

runs = sorted({r["run"] for r in rows})
per_run = N // len(runs)
extra = N - per_run * len(runs)
sample = []
for i, run in enumerate(runs):
    pool = [r for r in rows if r["run"] == run]
    by_target = collections.defaultdict(list)
    for r in pool:
        by_target[r["target"]].append(r)
    targets = list(by_target)
    random.shuffle(targets)
    want = per_run + (1 if i < extra else 0)
    picked, t = [], 0
    while len(picked) < want and targets:
        tg = targets[t % len(targets)]
        if by_target[tg]:
            picked.append(by_target[tg].pop(random.randrange(len(by_target[tg]))))
        else:
            targets.remove(tg)
            continue
        t += 1
    sample += picked

# make sure the hard cases are represented (swap in if missing)
for need in ("mcs", "multi_site", "ring_change"):
    have = sum(1 for r in sample if (r["method"] == need or r["coarse"] == need))
    if have < 8:
        pool = [r for r in rows if (r["method"] == need or r["coarse"] == need) and r not in sample]
        random.shuffle(pool)
        for k in range(8 - have):
            if pool:
                sample[random.randrange(len(sample))] = pool.pop()

random.shuffle(sample)
with open(f"{OUT}/edit_check_sheet.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["id", "run", "target", "parent", "candidate", "predicted_class", "predicted_label", "method",
                "correct (y/n)", "true_class (if wrong)", "note"])
    for i, r in enumerate(sample, 1):
        w.writerow([i, r["run"], r["target"], r["parent"], r["cand"], r["coarse"], r["label"], r["method"], "", "", ""])
print("wrote", len(sample), "rows;", collections.Counter(r["coarse"] for r in sample))
