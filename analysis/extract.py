"""Extract error classes, edit operations and reasoning samples from the Lead Optimization corpus.

Run with the venv that has rdkit:  ../data/.venv/bin/python extract.py
Outputs go to ../data/analysis/ (gitignored): errors.csv, edits.csv, reasoning_sample.jsonl, summary.json
Reuses the transcript parser from the throwaway prototype.
"""
import csv, importlib.util, json, os, random, re, collections

HERE = os.path.dirname(os.path.abspath(__file__))
TR = os.path.join(HERE, "..", "data", "traces")
OUT = os.path.join(HERE, "..", "data", "analysis")
os.makedirs(OUT, exist_ok=True)
spec = importlib.util.spec_from_file_location("pp", os.path.join(HERE, "..", "prototype", "trajectory_graphs", "PROTOTYPE_parse.py"))
pp = importlib.util.module_from_spec(spec); spec.loader.exec_module(pp)

COMMON_IMPORT_NAMES = {"Chem", "os", "sys", "json", "np", "pd", "Descriptors", "DataStructs", "RDConfig", "AllChem",
                       "Crippen", "Lipinski", "rdMolDescriptors", "FilterCatalog", "math", "re", "Draw"}


# ---------------- (a) error taxonomy ----------------
def defined_earlier(name, prior_code):
    rx = re.compile(rf"(^|\n)\s*(def {name}\b|class {name}\b|{name}\s*=|import .*\b{name}\b|from .* import .*\b{name}\b|for {name}\b)")
    return bool(rx.search(prior_code))


def classify_error(call, prior_code):
    tool, res = call["tool"], call["result"].strip()
    first = res.split("\n")[0]
    if tool != "python":
        if "budget exceeded" in first: return "budget_exceeded", tool, first
        if first.startswith("ERROR: File not found"): return "submit_before_write", "", first
        if "Tool '" in first and "failed" in first: return "tool_argument_error", tool, first
        if re.match(r"\s*(ERROR|Error)", res): return "tool_other_error", tool, first
        return None
    if "Traceback" not in res:
        return None
    last = [l for l in res.split("\n") if l.strip()][-1]
    exc = last.split(":")[0].strip()
    m = re.search(r"name '(\w+)' is not defined", last)
    if exc == "NameError" and m:
        n = m.group(1)
        if defined_earlier(n, prior_code):
            return "state_not_persisted", n, last
        if n in COMMON_IMPORT_NAMES:
            return "forgot_import", n, last
        return "undefined_name", n, last
    m = re.search(r"module '([\w.]+)' has no attribute '(\w+)'", last) or re.search(r"type object '(\w+)' has no attribute '(\w+)'", last)
    if exc == "AttributeError" and m:
        pkg = "rdkit" if "rdkit" in last or m.group(1) in ("Chem", "Descriptors", "FilterCatalogs") else ("bio" if "Bio" in last else "other")
        return f"api_hallucination_{pkg}", f"{m.group(1)}.{m.group(2)}", last
    m = re.search(r"No module named '([\w.]+)'", last) or re.search(r"cannot import name '(\w+)'", last)
    if exc in ("ModuleNotFoundError", "ImportError"):
        return "import_error", (m.group(1) if m else ""), last
    if exc == "TypeError" and "'module' object is not callable" in last:
        return "module_called_as_function", "", last
    if exc in ("SyntaxError", "IndentationError"):
        return "syntax_error", "", last
    if "Timeout" in last or "timed out" in res:
        return "timeout", "", last
    return f"other_{exc}", "", last


# ---------------- (b) edit operations ----------------
from rdkit import Chem, RDLogger
from rdkit.Chem import rdFMCS
RDLogger.DisableLog("rdApp.*")
SMI = re.compile(r"[A-Za-z0-9@+\-\[\]\(\)=#/\\.%:*]{8,}")


def valid_smiles(s):
    if not re.search(r"[A-Za-z]", s) or len(s) < 8:
        return None
    m = Chem.MolFromSmiles(s)
    return Chem.MolToSmiles(m) if m and m.GetNumHeavyAtoms() >= 8 else None


def reference_smiles(calls):
    pat = re.compile(r"(?i)(ref(erence)?[_ ]?(smiles|smi|mol)?|baseline|original|parent)[^\n]{0,20}?[:=]\s*['\"]?([A-Za-z0-9@+\-\[\]\(\)=#/\\.%:*]{8,})")
    for c in calls[:4]:
        for blob in (c["result"], c["code"]):
            for m in pat.finditer(blob):
                s = valid_smiles(m.group(4))
                if s: return s
    return None


def candidates(calls):
    out = []
    for c in calls:
        if c["tool"] in ("predict_admet", "predict_boltz"):
            for m in re.finditer(r'"smiles"\s*:\s*"([^"]+)"', c["code"]):
                s = valid_smiles(m.group(1))
                if s: out.append((c["turn"], s))
    return out


def strip_labels(smi):
    return re.sub(r"\[\d+\*\]", "*", smi)


def edit_between(ref, cand):
    r, c = Chem.MolFromSmiles(ref), Chem.MolFromSmiles(cand)
    if r is None or c is None: return None
    if ref == cand: return "IDENTICAL"
    res = rdFMCS.FindMCS([r, c], timeout=2, ringMatchesRingOnly=True, completeRingsOnly=True)
    if res.numAtoms < 6: return "NO_COMMON_CORE"
    core = Chem.MolFromSmarts(res.smartsString)
    def side(m):
        x = Chem.ReplaceCore(m, core, labelByIndex=False)
        if x is None: return ()
        frags = sorted(strip_labels(Chem.MolToSmiles(f)) for f in Chem.GetMolFrags(x, asMols=True, sanitizeFrags=False))
        return tuple(frags)
    a, b = side(r), side(c)
    # drop fragments shared by both sides (unchanged substituents)
    ca, cb = collections.Counter(a), collections.Counter(b)
    rem = sorted((ca - cb).elements()); add = sorted((cb - ca).elements())
    return ".".join(rem) + ">>" + ".".join(add)


# ---------------- main ----------------
def main():
    runs = sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}"))
    err_rows, edit_rows, reasoning = [], [], []
    ref_found = ref_total = 0
    for run in runs:
        status = {t["task_id"]: t["status"] for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}
        for task in open(f"{TR}/{run}/tasks.txt").read().split():
            calls = pp.parse(f"{TR}/{run}/transcripts/{task}.md")
            prior = ""
            for i, c in enumerate(calls):
                e = classify_error(c, prior)
                if e:
                    err_rows.append(dict(run=run, task=task, turn=c["turn"], tool=c["tool"], cls=e[0], detail=e[1], message=e[2][:160]))
                prior += "\n" + c["code"]
                if c["reasoning"] or c["lead"]:
                    reasoning.append(dict(run=run, task=task, status=status[task], pos=i / max(1, len(calls) - 1),
                                          turn=c["turn"], tool=c["tool"], text=(c["reasoning"] or c["lead"])[:500]))
            ref_total += 1
            ref = reference_smiles(calls)
            cands = candidates(calls)
            if ref: ref_found += 1
            if ref and cands:
                seen = set()
                for turn, s in cands:
                    if s in seen: continue
                    seen.add(s)
                    try:
                        ed = edit_between(ref, s)
                    except Exception:
                        ed = "EXTRACT_FAIL"
                    if ed: edit_rows.append(dict(run=run, task=task, status=status[task], turn=turn, is_final=(s == cands[-1][1]), ref=ref, cand=s, edit=ed))
    for name, rows in (("errors.csv", err_rows), ("edits.csv", edit_rows)):
        with open(f"{OUT}/{name}", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
    # stratified reasoning sample: run x position bucket x status
    random.seed(0)
    cells = collections.defaultdict(list)
    for r in reasoning:
        b = "early" if r["pos"] < .25 else ("late" if r["pos"] > .75 else "mid")
        cells[(r["run"], b, r["status"])].append(r)
    sample = []
    for k, v in sorted(cells.items()):
        for r in random.sample(v, min(4, len(v))): sample.append({**r, "bucket": k[1]})
    with open(f"{OUT}/reasoning_sample.jsonl", "w") as f:
        for r in sample: f.write(json.dumps(r) + "\n")
    summ = dict(trajectories=ref_total, reference_found=ref_found, errors=len(err_rows), edits=len(edit_rows), reasoning_sample=len(sample))
    json.dump(summ, open(f"{OUT}/summary.json", "w"), indent=1)
    print(summ)


if __name__ == "__main__":
    main()
