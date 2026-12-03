"""Build the hand-labelling sheet for taxonomy validation (ticket: Hand-label 100 reasoning texts).

Held-out: excludes the 294 texts used to draft the taxonomy. Stratified: 7 models x phase (early/mid/late) x status.
Outputs (gitignored, data/analysis/): label_sheet.csv (for the human), label_key.json (hidden metadata incl. ids).
Run: python3 analysis/make_label_sheet.py
"""
import csv, importlib.util, json, os, random, collections
HERE = os.path.dirname(os.path.abspath(__file__))
TR = os.path.join(HERE, "..", "data", "traces"); OUT = os.path.join(HERE, "..", "data", "analysis")
spec = importlib.util.spec_from_file_location("pp", os.path.join(HERE, "..", "prototype", "trajectory_graphs", "PROTOTYPE_parse.py"))
pp = importlib.util.module_from_spec(spec); spec.loader.exec_module(pp)
used = {(r["run"], r["task"], r["turn"]) for r in json.load(open(f"{OUT}/long_reasoning_sample.json"))}
MIN = {"claude_sonnet_46_med": 150, "kimi_k25_thinking_full": 150, "minimax_m27": 150, "gpt_54_med_full": 200, "gemini_31_pro_med_full": 200}
random.seed(11)
pool = collections.defaultdict(list)
for run in sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}")):
    status = {t["task_id"]: t["status"] for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}
    for task in open(f"{TR}/{run}/tasks.txt").read().split():
        calls = pp.parse(f"{TR}/{run}/transcripts/{task}.md")
        for i, c in enumerate(calls):
            t = (c["reasoning"] or c["lead"]).strip()
            if len(t) < MIN.get(run, 350) or (run, task, c["turn"]) in used: continue
            pos = i / max(1, len(calls) - 1)
            ph = "early" if pos < .25 else ("late" if pos > .75 else "mid")
            pool[(run, ph, status[task])].append(dict(run=run, task=task, turn=c["turn"], phase=ph, status=status[task], text=t[:1800]))
picked = []
for run in sorted({k[0] for k in pool}):
    cells = [k for k in pool if k[0] == run]
    per = 14 // 1
    # round-robin over the cells of this model until 14 picked
    pools = {k: random.sample(pool[k], len(pool[k])) for k in cells}
    n = 0
    while n < 14 and any(pools.values()):
        for k in sorted(pools):
            if pools[k] and n < 14: picked.append(pools[k].pop()); n += 1
random.shuffle(picked)
rows = []
for i, r in enumerate(picked, 1):
    r["id"] = i; rows.append(r)
json.dump(rows, open(f"{OUT}/label_key.json", "w"), indent=1)
with open(f"{OUT}/label_sheet.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["id", "text", "intent(1-10)", "moves (ordered, ;-separated)", "knowledge_source (if hypothesis)", "notes"])
    for r in rows: w.writerow([r["id"], r["text"], "", "", "", ""])
print(len(rows), collections.Counter(r["run"] for r in rows), collections.Counter((r["phase"], r["status"]) for r in rows))
