"""Label every reasoning text of one or more runs with the model labeller (labels PROVISIONAL, no human check).

Usage: ../data/.venv/bin/python label_corpus.py <model-id> <run> [<run> ...] [--effort none] [--workers 6] [--batch 8] [--tasks t1,t2,...]
Output: ../data/analysis/labels_<run>.jsonl (append-only; re-running resumes, retrying only failed texts).
Each record keeps the labeller's one-to-two sentence `reason` alongside the labels.
"""
import concurrent.futures as cf, importlib.util, json, os, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import label_texts as lt

spec = importlib.util.spec_from_file_location("pp", os.path.join(HERE, "..", "prototype", "trajectory_graphs", "PROTOTYPE_parse.py"))
pp = importlib.util.module_from_spec(spec); spec.loader.exec_module(pp)
TR = os.path.join(HERE, "..", "data", "traces")


def opt(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def label_run(run, model, effort, workers, batch, key, only=None):
    out = os.path.join(HERE, "..", "data", "analysis", f"labels_{run}.jsonl")
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line)
            if "error" not in r["label"]:
                done.add((r["task"], r["idx"]))
    jobs = []
    for task in open(f"{TR}/{run}/tasks.txt").read().split():
        if only and task not in only:
            continue
        for i, c in enumerate(pp.parse(f"{TR}/{run}/transcripts/{task}.md")):
            text = c["reasoning"] or c["lead"]
            if text and (task, i) not in done:
                jobs.append((task, i, c["turn"], text))
    chunks = [jobs[i:i + batch] for i in range(0, len(jobs), batch)]
    print(f"{run}: {len(jobs)} texts in {len(chunks)} batches ({len(done)} already done)", flush=True)
    lock, n = threading.Lock(), 0
    f = open(out, "a")

    def work(ch):
        labs, usage = lt.call_batch(model, [j[3] for j in ch], effort, key)
        return [dict(run=run, task=j[0], idx=j[1], turn=j[2], model=model, effort=effort, label=l) for j, l in zip(ch, labs)], usage

    with cf.ThreadPoolExecutor(workers) as ex:
        for recs, usage in ex.map(work, chunks):
            with lock:
                for r in recs:
                    f.write(json.dumps(r) + "\n")
                f.flush()
                n += len(recs)
                if (n // batch) % 50 == 0:
                    print(run, n, "/", len(jobs), flush=True)
    print(run, "finished", n, flush=True)


def main():
    model = sys.argv[1]
    runs = []
    for a in sys.argv[2:]:
        if a.startswith("--"):
            break
        runs.append(a)
    key = lt.load_key()
    only = set(opt("--tasks", "").split(",")) - {""} or None
    for run in runs:
        label_run(run, model, opt("--effort", "none"), int(opt("--workers", 6)), int(opt("--batch", 8)), key, only)


if __name__ == "__main__":
    main()
