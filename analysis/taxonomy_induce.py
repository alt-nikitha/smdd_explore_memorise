"""Hierarchical taxonomy induction by rounds (seed -> label -> propose -> merge -> accept), on the five-task pool.

Procedure (agreed in grilling):
  1. Seed tree: 10 intents (level 1) with the frozen moves as children (level 2).
  2. Round: label ~ROUND_SIZE texts; if something a text does has no node, the labeller proposes a new child under
     a named parent (name + one-line definition).
  3. Merge near-duplicate proposals (one model call); accept a cluster only if it is backed by >= MIN_TEXTS texts from
     >= MIN_MODELS models. Rarer ones are tracked, not added.
  4. Repeat on a fresh slice of the pool. Stop when the gap rate on the HELD-OUT set (never used for induction) is
     under TARGET_GAP. Then freeze and label everything once.

Closed fields (not induced): targeted property, expected direction, knowledge source.
Labels are provisional (model labeller, no human check).

Usage: ../data/.venv/bin/python taxonomy_induce.py round <n> | heldout | show
"""
import collections, concurrent.futures as cf, importlib.util, json, os, random, re, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import label_texts as lt

DATA = os.path.join(HERE, "..", "data")
OUT = os.path.join(DATA, "analysis", "induction")
os.makedirs(OUT, exist_ok=True)
MODEL = "moonshotai/Kimi-K3"
TASKS = ["smdd_004_ABL1_11", "smdd_004_CYP19A1_7", "smdd_004_CYP1B1_4", "smdd_004_Cathepsin_K_13", "smdd_004_EGFR_17"]
ROUND_SIZE, HELDOUT_SIZE, BATCH = 250, 300, 8
MIN_TEXTS, MIN_MODELS, TARGET_GAP = 6, 3, 0.02

TARGET_PROPS = ["clearance", "herg", "bbb", "solubility", "cyp3a4", "caco2", "ppb", "ames", "binding_affinity",
                "similarity", "logp", "tpsa", "mw", "sa"]
PROPERTIES = ["clearance", "herg", "bbb", "solubility", "cyp3a4", "caco2", "ppb", "ames", "binding_affinity",
              "similarity", "logp", "tpsa", "mw", "sa", "multiple", "unspecified"]
DIRECTIONS = ["up", "down", "hold", "none"]

# which intent each frozen move sits under in the seed tree (a judgement call; the induction can add and re-parent)
SEED_PARENT = {
    "B1": "I4", "B2": "I4", "B3": "I4", "B4": "I4", "B5": "I4", "B6": "I4", "B7": "I4", "B8": "I4", "B9": "I4",
    "B10": "I4", "B11": "I4",
    "C1": "I3", "C2": "I5", "C3": "I5", "C4": "I5", "C5": "I5", "C6": "I5", "C7": "I5", "C8": "I6",
    "D1": "I3", "D2": "I3", "D3": "I8", "D4": "I8", "D5": "I7",
    "E1": "I9", "E2": "I9", "E3": "I10", "E4": "I10",
}


def seed_tree():
    nodes = {}
    for k, v in lt.INTENTS.items():
        nodes[f"I{k}"] = dict(name=v, definition="", parent=None, origin="seed")
    for code, name in lt.MOVES.items():
        nodes[code] = dict(name=name, definition="", parent=SEED_PARENT[code], origin="seed")
    return nodes


def load_tree(version):
    p = os.path.join(OUT, f"taxonomy_v{version}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def save_tree(nodes, version):
    json.dump(nodes, open(os.path.join(OUT, f"taxonomy_v{version}.json"), "w"), indent=1)


def roots(nodes):
    return sorted((k for k, v in nodes.items() if v["parent"] is None), key=lambda k: int(k[1:]))


def render_tree(nodes):
    lines = []
    for iid in roots(nodes):
        lines.append(f"{iid}  {nodes[iid]['name']}")
        def kids(pid, depth):
            for nid, n in nodes.items():
                if n["parent"] == pid:
                    d = f" - {n['definition']}" if n["definition"] else ""
                    lines.append("  " * depth + f"{nid}  {n['name']}{d}")
                    kids(nid, depth + 1)
        kids(iid, 1)
    return "\n".join(lines)


# ---------------- text pool ----------------
def load_pool():
    spec = importlib.util.spec_from_file_location("pp", os.path.join(HERE, "..", "prototype", "trajectory_graphs", "PROTOTYPE_parse.py"))
    pp = importlib.util.module_from_spec(spec); spec.loader.exec_module(pp)
    TR = os.path.join(DATA, "traces")
    pool = []
    for run in sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}")):
        for task in TASKS:
            p = f"{TR}/{run}/transcripts/{task}.md"
            if not os.path.exists(p):
                continue
            calls = pp.parse(p)
            n = len(calls)
            for i, c in enumerate(calls):
                t = c["reasoning"] or c["lead"]
                if t:
                    pos = i / max(1, n - 1)
                    pool.append(dict(id=f"{run}|{task}|{i}", run=run, task=task, idx=i,
                                     phase="early" if pos < .25 else ("late" if pos > .75 else "mid"), text=t[:2000]))
    return pool


def split_pool(pool):
    p = os.path.join(OUT, "split.json")
    if os.path.exists(p):
        s = json.load(open(p))
    else:
        rng = random.Random(2026)
        ids = [x["id"] for x in pool]
        rng.shuffle(ids)
        s = dict(heldout=ids[:HELDOUT_SIZE], induction=ids[HELDOUT_SIZE:])
        json.dump(s, open(p, "w"))
    byid = {x["id"]: x for x in pool}
    return [byid[i] for i in s["heldout"]], [byid[i] for i in s["induction"]]


# ---------------- model calls ----------------
def post(body, key, retries=5):
    req = urllib.request.Request(lt.BASE, json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = "unknown"
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=600, context=lt._CTX) as r:
                d = json.load(r)
            return json.loads(d["choices"][0]["message"]["content"]), d.get("usage", {})
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            if e.code in (429, 503) and a < retries - 1:
                time.sleep(2 ** a + 1)
                continue
            break
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:120]}"
            if a < retries - 1:
                time.sleep(2)
                continue
    return {"error": err}, {}


def label_system(nodes):
    return f"""You label short pieces of an AI agent's reasoning from a drug-design task (optimizing a ligand under property constraints).
Use ONLY this taxonomy. Each node has an id, a name, and sometimes a definition. Level 1 nodes are intents; indented nodes are finer moves under them.

{render_tree(nodes)}

For each text return an object with:
- n: the text number.
- reason: one or two sentences saying what the text does and which nodes fit.
- intent: the single best level-1 intent id (the unindented ids above).
- nodes: up to 3 finer node ids (any depth) that the text actually performs; [] if none.
- knowledge_source: REQUIRED when intent is I4 (a hypothesis move), else null. One of: {", ".join(lt.SOURCES)}.
- targets: when intent is I4 (a hypothesis), a list of up to 4 objects {{property, direction}}, ONE PER PROPERTY the text explicitly aims to change
  (property is one of: {", ".join(TARGET_PROPS)}; direction is up, down or hold). Use [] if the text names no specific property
  (for example 'try more variations'). Never invent a catch-all; list the properties it actually names. For other intents use [].
- proposals: if the text does something that NO existing node covers, propose a new child: {{parent: an existing node id, name: a short name, definition: one line}}. Use [] when the taxonomy already covers the text. Propose only for a real gap, not a rewording of an existing node; at most 2 per text.
Label what the text does, not what it could do."""


def label_schema(nodes):
    ids = list(nodes)
    item = {
        "type": "object",
        "properties": {
            "n": {"type": "integer"},
            "reason": {"type": "string"},
            "intent": {"type": "string", "enum": roots(nodes)},
            "nodes": {"type": "array", "items": {"type": "string", "enum": ids}, "maxItems": 3},
            "knowledge_source": {"anyOf": [{"type": "string", "enum": lt.SOURCES}, {"type": "null"}]},
            "targets": {"type": "array", "maxItems": 4, "items": {
                "type": "object",
                "properties": {"property": {"type": "string", "enum": TARGET_PROPS}, "direction": {"type": "string", "enum": ["up", "down", "hold"]}},
                "required": ["property", "direction"], "additionalProperties": False}},
            "proposals": {"type": "array", "maxItems": 2, "items": {
                "type": "object",
                "properties": {"parent": {"type": "string", "enum": ids}, "name": {"type": "string"}, "definition": {"type": "string"}},
                "required": ["parent", "name", "definition"], "additionalProperties": False}},
        },
        "required": ["n", "reason", "intent", "nodes", "knowledge_source", "targets", "proposals"],
        "additionalProperties": False,
    }
    return {"name": "labels", "strict": True, "schema": {"type": "object", "properties": {"labels": {"type": "array", "items": item}},
                                                           "required": ["labels"], "additionalProperties": False}}


def label_batch(nodes, items, key):
    numbered = "\n\n".join(f"[{i + 1}]\n{x['text'][:1500]}" for i, x in enumerate(items))
    body = {"model": MODEL, "temperature": 0, "reasoning_effort": "none",
            "messages": [{"role": "system", "content": label_system(nodes) + f"\nYou will get {len(items)} numbered texts; return one object per text, in order."},
                         {"role": "user", "content": "Texts to label:\n\n" + numbered}],
            "response_format": {"type": "json_schema", "json_schema": label_schema(nodes)},
            "max_completion_tokens": 500 * len(items) + 500}
    res, _ = post(body, key)
    if "error" in res:
        return [{"error": res["error"]}] * len(items)
    by_n = {x["n"]: x for x in res["labels"]}
    return [by_n.get(i + 1, {"error": "missing"}) for i in range(len(items))]


def label_all(nodes, items, key, workers=6):
    chunks = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    with cf.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda ch: label_batch(nodes, ch, key), chunks))
    out = []
    for ch, labs in zip(chunks, res):
        for x, l in zip(ch, labs):
            out.append({**{k: x[k] for k in ("id", "run", "task", "idx", "phase")}, "label": l})
    return out


# ---------------- merge ----------------
def merge_proposals(nodes, props, key):
    """props: [{pid, parent, name, definition, text_id, run, task}] -> clusters with support computed in code."""
    if not props:
        return []
    listing = "\n".join(f"[{p['pid']}] parent={p['parent']} | {p['name']}: {p['definition']}" for p in props)
    ids = list(nodes)
    schema = {"name": "clusters", "strict": True, "schema": {"type": "object", "properties": {"clusters": {"type": "array", "items": {
        "type": "object", "properties": {"name": {"type": "string"}, "definition": {"type": "string"},
                                         "parent": {"type": "string", "enum": ids},
                                         "members": {"type": "array", "items": {"type": "integer"}}},
        "required": ["name", "definition", "parent", "members"], "additionalProperties": False}}},
        "required": ["clusters"], "additionalProperties": False}}
    sysmsg = ("You merge proposed taxonomy additions. Group proposals that describe the same reasoning move, even if worded "
              "differently; give each group one canonical name, a one-line definition and its best parent (an existing node id). "
              "Do NOT merge things that are genuinely different. A proposal that merely rewords an existing node should be "
              "put in its own group with that node as parent... but name it after the existing node so it can be rejected as a duplicate.\n\n"
              f"Existing taxonomy:\n{render_tree(nodes)}")
    body = {"model": MODEL, "temperature": 0, "reasoning_effort": "low",
            "messages": [{"role": "system", "content": sysmsg}, {"role": "user", "content": "Proposals:\n" + listing}],
            "response_format": {"type": "json_schema", "json_schema": schema}, "max_completion_tokens": 8000}
    res, _ = post(body, key)
    if "error" in res:
        raise SystemExit("merge failed: " + res["error"])
    byp = {p["pid"]: p for p in props}
    out = []
    for c in res["clusters"]:
        mem = [byp[m] for m in c["members"] if m in byp]
        texts = {m["text_id"] for m in mem}
        out.append(dict(name=c["name"], definition=c["definition"], parent=c["parent"], n_texts=len(texts),
                        models=sorted({m["run"] for m in mem}), tasks=sorted({m["task"] for m in mem}), members=len(mem)))
    return sorted(out, key=lambda c: -c["n_texts"])


# ---------------- commands ----------------
def stats(labels):
    ok = [x for x in labels if "error" not in x["label"]]
    gap = sum(1 for x in ok if x["label"]["proposals"]) / max(1, len(ok))
    return ok, gap


def run_round(r):
    key = lt.load_key()
    tree = load_tree(r - 1) if r > 1 else None
    if tree is None:
        if r != 1:
            raise SystemExit(f"taxonomy_v{r - 1}.json missing")
        tree = seed_tree()
        save_tree(tree, 0)
    pool = load_pool()
    held, induction = split_pool(pool)
    rng = random.Random(100 + r)
    used = set()
    for k in range(1, r):
        p = os.path.join(OUT, f"round{k}_labels.json")
        if os.path.exists(p):
            used |= {x["id"] for x in json.load(open(p))}
    fresh = [x for x in induction if x["id"] not in used]
    # stratify by run
    byrun = collections.defaultdict(list)
    for x in fresh:
        byrun[x["run"]].append(x)
    per = ROUND_SIZE // len(byrun)
    sample = []
    for run, xs in byrun.items():
        rng.shuffle(xs)
        sample += xs[:per]
    print(f"round {r}: labelling {len(sample)} texts with a tree of {len(tree)} nodes", flush=True)
    labels = label_all(tree, sample, key)
    json.dump(labels, open(os.path.join(OUT, f"round{r}_labels.json"), "w"), indent=1)
    ok, gap = stats(labels)
    props, pid = [], 0
    for x in ok:
        for p in x["label"]["proposals"]:
            pid += 1
            props.append(dict(pid=pid, parent=p["parent"], name=p["name"], definition=p["definition"],
                              text_id=x["id"], run=x["run"], task=x["task"]))
    clusters = merge_proposals(tree, props, key)
    accepted, tracked = [], []
    for c in clusters:
        (accepted if c["n_texts"] >= MIN_TEXTS and len(c["models"]) >= MIN_MODELS else tracked).append(c)
    # dedupe against existing names (case-insensitive) as a guard
    existing = {n["name"].lower() for n in tree.values()}
    new_tree = dict(tree)
    added = []
    for c in accepted:
        if c["name"].lower() in existing:
            tracked.append({**c, "note": "duplicate of an existing node name"})
            continue
        nid = f"R{r}.{len(added) + 1}"
        new_tree[nid] = dict(name=c["name"], definition=c["definition"], parent=c["parent"], origin=f"round{r}",
                             support=dict(texts=c["n_texts"], models=len(c["models"])))
        added.append((nid, c))
    save_tree(new_tree, r)
    # held-out gap under the NEW tree
    hlab = label_all(new_tree, held, key)
    json.dump(hlab, open(os.path.join(OUT, f"round{r}_heldout_labels.json"), "w"), indent=1)
    hok, hgap = stats(hlab)
    md = [f"# Round {r}", "", f"- induction texts labelled: {len(ok)} ({len(labels) - len(ok)} failed)",
          f"- gap rate this round (texts with a proposal): {gap:.1%}",
          f"- raw proposals: {len(props)}, merged into {len(clusters)} clusters",
          f"- accepted (>= {MIN_TEXTS} texts from >= {MIN_MODELS} models): {len(added)}",
          f"- HELD-OUT gap rate under the updated tree: {hgap:.1%} (target < {TARGET_GAP:.0%}), n={len(hok)}", "",
          "## Added", ""]
    for nid, c in added:
        md.append(f"- **{nid}** under `{c['parent']}` ({tree[c['parent']]['name']}): **{c['name']}** - {c['definition']}  "
                  f"[{c['n_texts']} texts, {len(c['models'])} models, {len(c['tasks'])} tasks]")
    md += ["", "## Tracked, not added (too rare or a duplicate)", ""]
    for c in tracked[:25]:
        md.append(f"- under `{c['parent']}`: {c['name']} - {c['definition']}  [{c['n_texts']} texts, {len(c['models'])} models]"
                  + (f" ({c['note']})" if c.get("note") else ""))
    md += ["", "## Intent distribution", "", str(sorted(collections.Counter(x["label"]["intent"] for x in ok).items(), key=lambda kv: int(kv[0][1:])))]
    hyp = [x for x in ok if x["label"]["intent"] == "I4"]
    md += ["", f"## Hypotheses (I4): {len(hyp)}", "",
           "(targets field replaced the single targeted property after round 1)"]
    open(os.path.join(OUT, f"round{r}_report.md"), "w").write("\n".join(md))
    print("\n".join(md))


def heldout_cmd():
    pool = load_pool()
    held, induction = split_pool(pool)
    print(len(pool), "texts;", len(held), "held out;", len(induction), "induction pool")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "round":
        run_round(int(sys.argv[2]))
    elif cmd == "heldout":
        heldout_cmd()
    elif cmd == "show":
        print(render_tree(load_tree(int(sys.argv[2])) or seed_tree()))


# ================= open coding (replaces "propose if nothing fits", which failed the positive control) =================
def open_code(items, key, workers=6):
    """Free-form phrases per text, WITHOUT showing the taxonomy, so the labeller cannot fit to a menu."""
    schema = {"name": "codes", "strict": True, "schema": {"type": "object", "properties": {"labels": {"type": "array", "items": {
        "type": "object", "properties": {"n": {"type": "integer"}, "moves": {"type": "array", "items": {"type": "string"}, "maxItems": 2}},
        "required": ["n", "moves"], "additionalProperties": False}}}, "required": ["labels"], "additionalProperties": False}}
    sysmsg = ("Each text is a short piece of an AI agent's reasoning while optimizing a drug-like molecule under property constraints. "
              "For each text, name the reasoning move it performs as 1 or 2 short verb phrases (3-8 words each), e.g. 'compare predicted "
              "value against the task threshold'. Name what the agent is DOING in its reasoning, not the chemistry topic. Return one object per text, in order.")
    def one(ch):
        numbered = "\n\n".join(f"[{i + 1}]\n{x['text'][:1500]}" for i, x in enumerate(ch))
        body = {"model": MODEL, "temperature": 0, "reasoning_effort": "none",
                "messages": [{"role": "system", "content": sysmsg}, {"role": "user", "content": numbered}],
                "response_format": {"type": "json_schema", "json_schema": schema}, "max_completion_tokens": 200 * len(ch) + 300}
        res, _ = post(body, key)
        if "error" in res:
            return [[] for _ in ch]
        by = {x["n"]: x["moves"] for x in res["labels"]}
        return [by.get(i + 1, []) for i in range(len(ch))]
    chunks = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    with cf.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, chunks))
    return [(x, m) for ch, ms in zip(chunks, res) for x, m in zip(ch, ms)]


def cluster_against_tree(nodes, coded, key):
    """Cluster all phrases and say, per cluster, which existing node covers it ('none' if nothing does)."""
    phr = []
    for x, ms in coded:
        for m in ms:
            phr.append(dict(pid=len(phr) + 1, phrase=m, text_id=x["id"], run=x["run"], task=x["task"]))
    listing = "\n".join(f"[{p['pid']}] {p['phrase']}" for p in phr)
    ids = list(nodes)
    schema = {"name": "clusters", "strict": True, "schema": {"type": "object", "properties": {"clusters": {"type": "array", "items": {
        "type": "object", "properties": {"name": {"type": "string"}, "definition": {"type": "string"},
                                         "covered_by": {"type": "string", "enum": ids + ["none"]},
                                         "parent": {"type": "string", "enum": ids},
                                         "members": {"type": "array", "items": {"type": "integer"}}},
        "required": ["name", "definition", "covered_by", "parent", "members"], "additionalProperties": False}}},
        "required": ["clusters"], "additionalProperties": False}}
    sysmsg = ("You are building a taxonomy of reasoning moves. Below are short free-form phrases, each naming a move an agent made. "
              "Group phrases that name the same move. For each group give a canonical name, a one-line definition, and decide: "
              "covered_by = the id of the existing taxonomy node whose DEFINITION genuinely covers the whole group, or 'none' if no existing "
              "node does (be strict: a node that is merely related or broader does not cover it). parent = the best existing node to attach "
              "a new child under if covered_by is 'none'. Every phrase id must appear in exactly one group.\n\n"
              f"Existing taxonomy:\n{render_tree(nodes)}")
    body = {"model": MODEL, "temperature": 0, "reasoning_effort": "low",
            "messages": [{"role": "system", "content": sysmsg}, {"role": "user", "content": "Phrases:\n" + listing}],
            "response_format": {"type": "json_schema", "json_schema": schema}, "max_completion_tokens": 20000}
    res, _ = post(body, key)
    if "error" in res:
        raise SystemExit("clustering failed: " + res["error"])
    byp = {p["pid"]: p for p in phr}
    out = []
    for c in res["clusters"]:
        mem = [byp[m] for m in c["members"] if m in byp]
        out.append(dict(name=c["name"], definition=c["definition"], covered_by=c["covered_by"], parent=c["parent"],
                        n_texts=len({m["text_id"] for m in mem}), models=sorted({m["run"] for m in mem}),
                        tasks=sorted({m["task"] for m in mem}), examples=[m["phrase"] for m in mem[:3]]))
    return sorted(out, key=lambda c: -c["n_texts"]), len(phr)


def control(drop, n=245):
    """Positive control: remove nodes, run open coding, check the clusters recover them as 'none'-covered."""
    key = lt.load_key()
    tree = load_tree(0)
    ablated = {k: v for k, v in tree.items() if k not in drop}
    pool = load_pool()
    held, induction = split_pool(pool)
    rng = random.Random(101)
    byrun = collections.defaultdict(list)
    for x in induction:
        byrun[x["run"]].append(x)
    sample = []
    for xs in byrun.values():
        rng.shuffle(xs)
        sample += xs[:n // len(byrun)]
    coded = open_code(sample, key)
    clusters, nph = cluster_against_tree(ablated, coded, key)
    print(f"control: dropped {drop}; {len(sample)} texts, {nph} phrases, {len(clusters)} clusters")
    for c in clusters:
        if c["covered_by"] == "none" or c["n_texts"] >= 12:
            print(f"  {c['n_texts']:3d} texts {len(c['models'])} models  covered_by={c['covered_by']:5s} parent={c['parent']:4s} {c['name']} :: {c['definition'][:90]}")
    return clusters


if __name__ == "__main__" and sys.argv[1] == "control":
    control(sys.argv[2].split(","))


def open_round(r, heldout=True):
    key = lt.load_key()
    tree = load_tree(r - 1) if r > 1 else seed_tree()
    if r == 1:
        save_tree(tree, 0)
    pool = load_pool()
    held, induction = split_pool(pool)
    used = set()
    for k in range(1, r):
        p = os.path.join(OUT, f"open{k}_texts.json")
        if os.path.exists(p):
            used |= set(json.load(open(p)))
    rng = random.Random(500 + r)
    byrun = collections.defaultdict(list)
    for x in induction:
        if x["id"] not in used:
            byrun[x["run"]].append(x)
    sample = []
    for xs in byrun.values():
        rng.shuffle(xs)
        sample += xs[:ROUND_SIZE // len(byrun)]
    json.dump([x["id"] for x in sample], open(os.path.join(OUT, f"open{r}_texts.json"), "w"))
    print(f"open round {r}: {len(sample)} texts, tree of {len(tree)} nodes", flush=True)
    clusters, nph = cluster_against_tree(tree, open_code(sample, key), key)
    existing = {n["name"].lower() for n in tree.values()}
    new_tree, added, tracked = dict(tree), [], []
    for c in clusters:
        if c["covered_by"] != "none":
            continue
        if c["n_texts"] >= MIN_TEXTS and len(c["models"]) >= MIN_MODELS and c["name"].lower() not in existing:
            nid = f"R{r}.{len(added) + 1}"
            new_tree[nid] = dict(name=c["name"], definition=c["definition"], parent=c["parent"], origin=f"open{r}",
                                 support=dict(texts=c["n_texts"], models=len(c["models"])))
            added.append((nid, c))
        else:
            tracked.append(c)
    save_tree(new_tree, r)
    # held-out gap under the NEW tree: share of held-out texts with a phrase in an uncovered cluster
    unc, unc_texts, hgap = [], 0, float("nan")
    if heldout:
        hc = open_code(held, key)
        hclusters, _ = cluster_against_tree(new_tree, hc, key)
        unc = [c for c in hclusters if c["covered_by"] == "none"]
        unc_texts = sum(c["n_texts"] for c in unc)  # upper bound: a text can sit in 2 clusters
        hgap = min(1.0, unc_texts / len(held))
    md = [f"# Open-coding round {r}", "", f"- induction texts: {len(sample)}, phrases: {nph}, clusters: {len(clusters)}",
          f"- accepted additions (uncovered, >= {MIN_TEXTS} texts, >= {MIN_MODELS} models): {len(added)}",
          (f"- HELD-OUT ({len(held)} texts) texts in still-uncovered clusters under the new tree: {unc_texts} (<= {hgap:.1%}); target < {TARGET_GAP:.0%}" if heldout else "- held-out check skipped this round"), "",
          "## Added", ""]
    for nid, c in added:
        md.append(f"- **{nid}** under `{c['parent']}` ({tree[c['parent']]['name'][:50]}): **{c['name']}** - {c['definition']}  [{c['n_texts']} texts, {len(c['models'])} models, {len(c['tasks'])} tasks]  e.g. {c['examples'][:2]}")
    md += ["", "## Uncovered but below the bar (tracked)", ""]
    for c in tracked:
        md.append(f"- under `{c['parent']}`: {c['name']} - {c['definition']}  [{c['n_texts']} texts, {len(c['models'])} models]")
    md += ["", "## Held-out: uncovered clusters under the new tree", ""]
    for c in unc:
        md.append(f"- under `{c['parent']}`: {c['name']} - {c['definition']}  [{c['n_texts']} texts, {len(c['models'])} models]")
    open(os.path.join(OUT, f"open{r}_report.md"), "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__" and sys.argv[1] == "open":
    open_round(int(sys.argv[2]), heldout="--no-heldout" not in sys.argv)


def final_pass():
    """Label every text in the five-task pool ONCE with the frozen tree (no further induction)."""
    key = lt.load_key()
    tree = json.load(open(os.path.join(OUT, "taxonomy_frozen.json")))
    pool = load_pool()
    print(f"final pass: {len(pool)} texts, frozen tree of {len(tree)} nodes", flush=True)
    labels = label_all(tree, pool, key)
    json.dump(labels, open(os.path.join(DATA, "analysis", "labels_v3_5tasks.json"), "w"))
    ok = [x for x in labels if "error" not in x["label"]]
    print("labelled", len(ok), "failed", len(labels) - len(ok), "gap rate", f"{sum(1 for x in ok if x['label']['proposals'])/max(1,len(ok)):.1%}")
    print("intents", sorted(collections.Counter(x["label"]["intent"] for x in ok).items(), key=lambda kv: int(kv[0][1:])))


if __name__ == "__main__" and sys.argv[1] == "final":
    final_pass()
