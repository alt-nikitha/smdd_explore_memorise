"""Edit extractor v2: matched-molecular-pair (rdMMPA) with an MCS fallback.

Implements the edit-representation decision in docs/SPEC.md (A2):
  - coarse edit class from a fixed vocabulary, exact `removed>>added` label alongside
  - step delta against the nearest earlier candidate (highest Tanimoto, ties to most recent)
  - canonicalisation ignoring stereo, tautomer, protonation; salts stripped
  - repeat submission of the same canonical molecule is a re-check, not a new edit

Library: classify_step(parent_smiles, cand_smiles) -> dict
CLI:     ../data/.venv/bin/python edits_v2.py            (full corpus -> data/analysis/edits_v2.csv)
         ../data/.venv/bin/python edits_v2.py --self-test
"""
import collections, csv, importlib.util, json, os, re, sys

from rdkit import Chem, DataStructs, RDLogger
from rdkit.Chem import AllChem, rdFMCS, rdMMPA
from rdkit.Chem.MolStandardize import rdMolStandardize

RDLogger.DisableLog("rdApp.*")
HERE = os.path.dirname(os.path.abspath(__file__))

LBL = r"\[(?:\*:(\d+)|(\d+)\*)\]"
def _ck(smi):
    """Label-free canonical SMILES of a fragment (dummies as *)."""
    smi = re.sub(LBL, "*", smi)
    m = Chem.MolFromSmiles(smi)
    return Chem.MolToSmiles(m) if m is not None else smi


SCAFFOLD_FRAC = 0.6  # tunable; checked in the 100-edit hand check
HALOGENS = {9, 17, 35, 53}
COARSE_CLASSES = ["add_alkyl", "add_halogen", "add_polar", "remove_group", "swap_halogen", "swap_group",
                  "ring_change", "scaffold_change", "multi_site", "no_edit", "unknown"]

_chooser = rdMolStandardize.LargestFragmentChooser()
_uncharger = rdMolStandardize.Uncharger()
_taut = rdMolStandardize.TautomerEnumerator()
_taut.SetMaxTautomers(40)
_taut.SetMaxTransforms(100)


# ---------------- canonicalisation ----------------
def canonical(smi, tautomers=True):
    """Canonical SMILES ignoring stereo, tautomer and protonation; salts stripped. None if invalid."""
    m = Chem.MolFromSmiles(smi)
    if m is None:
        return None
    try:
        m = _chooser.choose(m)
        m = _uncharger.uncharge(m)
        if tautomers:
            m = _taut.Canonicalize(m)
        Chem.RemoveStereochemistry(m)
    except Exception:
        pass
    return Chem.MolToSmiles(m, isomericSmiles=False)


# ---------------- chain classification ----------------
def _atoms(smi):
    m = Chem.MolFromSmiles(smi, sanitize=False)
    if m is None:
        return []
    return [a for a in m.GetAtoms() if a.GetAtomicNum() != 0]


def _ring_info(smi):
    """(n_rings, n_aromatic_atoms, n_sp3_ring_atoms) of a chain, tolerant of dummy atoms."""
    m = Chem.MolFromSmiles(smi, sanitize=False)
    if m is None:
        return (0, 0, 0)
    try:
        Chem.FastFindRings(m)
    except Exception:
        pass
    ri = m.GetRingInfo()
    arom = sum(1 for a in m.GetAtoms() if a.GetIsAromatic())
    ring_atoms = {i for r in ri.AtomRings() for i in r}
    sp3 = sum(1 for i in ring_atoms if not m.GetAtomWithIdx(i).GetIsAromatic())
    return (ri.NumRings(), arom, sp3)


def _ring_elements(smi):
    m = Chem.MolFromSmiles(smi, sanitize=False)
    if m is None:
        return ()
    try:
        Chem.FastFindRings(m)
    except Exception:
        pass
    idx = {i for r in m.GetRingInfo().AtomRings() for i in r}
    return tuple(sorted(m.GetAtomWithIdx(i).GetAtomicNum() for i in idx))


def classify_site(removed, added):
    """Coarse class for one attachment site given chain SMILES (possibly empty)."""
    if not removed and not added:
        return "no_edit"
    if not removed:
        atoms = _atoms(added)
        z = {a.GetAtomicNum() for a in atoms}
        if z & {7, 8, 15, 16}:
            return "add_polar"
        if z & HALOGENS:
            return "add_halogen"
        return "add_alkyl"
    if not added:
        return "remove_group"
    ra, aa = {a.GetAtomicNum() for a in _atoms(removed)}, {a.GetAtomicNum() for a in _atoms(added)}
    if ra <= HALOGENS and aa <= HALOGENS:
        return "swap_halogen"
    if _ring_info(removed) != _ring_info(added) and (_ring_info(removed)[0] or _ring_info(added)[0]):
        return "ring_change"
    if _ring_info(removed)[0] and _ring_info(added)[0] and _ring_elements(removed) != _ring_elements(added):
        return "ring_change"  # same ring pattern, different ring atoms (e.g. phenyl -> pyridyl)
    return "swap_group"


def combine(sites):
    """Combine per-site classes into one coarse class (3+ sites collapse to multi_site)."""
    sites = [s for s in sites if s != "no_edit"]
    if not sites:
        return "no_edit", ()
    if len(sites) == 1:
        return sites[0], tuple(sites)
    if len(sites) >= 3:
        return "multi_site", tuple(sorted(sites))
    return "multi_site", tuple(sorted(sites))  # two sites: class stays multi_site, set carried separately


# ---------------- MMP matching ----------------
def _relabel(core_smi, chains):
    """Renumber attachment labels by canonical rank of the core atom they attach to."""
    core = Chem.MolFromSmiles(core_smi, sanitize=False)
    if core is None:
        return None
    try:
        core.UpdatePropertyCache(strict=False)
        Chem.FastFindRings(core)
    except Exception:
        pass
    ranks = list(Chem.CanonicalRankAtoms(core, breakTies=True))
    dummies = []
    for a in core.GetAtoms():
        if a.GetAtomicNum() == 0:
            nb = a.GetNeighbors()
            if not nb:
                return None
            dummies.append((ranks[nb[0].GetIdx()], a.GetAtomMapNum() or a.GetIsotope(), a.GetIdx()))
    dummies.sort()
    remap = {old: new + 1 for new, (_, old, _) in enumerate(dummies)}
    core_key = _ck(core_smi)
    # canonical unlabeled core is enough as a key; chains keyed by their new site number
    out = {}
    for ch in chains.split("."):
        m = re.search(LBL, ch)
        if not m:
            return None
        old = int(m.group(1) or m.group(2))
        if old not in remap:
            return None
        out[remap[old]] = _ck(ch)
    return core_key, out


def _fragmentations(mol, max_cuts=3):
    """{(core_key, n_cuts): [ {site: chain}, ... ]} for multi-cut; single-cut handled separately."""
    res = collections.defaultdict(list)
    try:
        frags = rdMMPA.FragmentMol(mol, maxCuts=max_cuts, maxCutBonds=30, resultsAsMols=False)
    except Exception:
        return res
    # hydrogen-substitution sites: a group added at (or removed to) an implicit H
    for atom in mol.GetAtoms():
        if atom.GetTotalNumHs() > 0 and atom.GetAtomicNum() > 1:
            rw = Chem.RWMol(mol)
            d = rw.AddAtom(Chem.Atom(0))
            rw.AddBond(atom.GetIdx(), d, Chem.BondType.SINGLE)
            if atom.GetIsAromatic() or atom.GetNumExplicitHs():
                pass
            try:
                Chem.SanitizeMol(rw)
                key = _ck(Chem.MolToSmiles(rw))
                res[(key, 1)].append({1: ""})
            except Exception:
                pass
    for core, chains in frags:
        if not core:  # single cut: 'chains' is two fragments; each can be the constant part
            parts = chains.split(".")
            if len(parts) != 2:
                continue
            for i in (0, 1):
                const, var = parts[i], parts[1 - i]
                key = _ck(const)
                res[(key, 1)].append({1: _ck(var)})
            continue
        rl = _relabel(core, chains)
        if rl is None:
            continue
        key, ch = rl
        res[(key, len(ch))].append(ch)
    return res


def _heavy(smi):
    return len(_atoms(smi))


def mmp_edit(parent, cand, max_cuts=3, max_change_frac=0.7):
    """Best matched pair between parent and cand. Returns list of (removed, added) per site, or None."""
    pm, cm = Chem.MolFromSmiles(parent), Chem.MolFromSmiles(cand)
    if pm is None or cm is None:
        return None
    fp, fc = _fragmentations(pm, max_cuts), _fragmentations(cm, max_cuts)
    best = None
    for key in fp.keys() & fc.keys():
        core_atoms = _heavy(key[0])
        if core_atoms < 3:
            continue
        for a in fp[key]:
            for b in fc[key]:
                sites = sorted(a)
                pairs = [(a[s], b.get(s, "")) for s in sites]
                changed = [(x, y) for x, y in pairs if x != y]
                if not changed:
                    continue
                size = max(sum(_heavy(x) for x, _ in changed), sum(_heavy(y) for _, y in changed))
                if size > max_change_frac * min(pm.GetNumHeavyAtoms(), cm.GetNumHeavyAtoms()):
                    continue  # the "change" is most of the molecule: not an edit of a shared scaffold
                cost = (len(changed), sum(_heavy(x) + _heavy(y) for x, y in changed))
                if best is None or cost < best[0]:
                    best = (cost, changed)
    return best[1] if best else None


def mcs_fallback(parent, cand):
    """Fallback when no matched pair is found: ring-aware MCS; returns class, label."""
    pm, cm = Chem.MolFromSmiles(parent), Chem.MolFromSmiles(cand)
    n = min(pm.GetNumHeavyAtoms(), cm.GetNumHeavyAtoms())
    strict = rdFMCS.FindMCS([pm, cm], timeout=2, ringMatchesRingOnly=True)
    if strict.numAtoms < SCAFFOLD_FRAC * n:
        return "scaffold_change", ""
    res = rdFMCS.FindMCS([pm, cm], timeout=2, ringMatchesRingOnly=True, completeRingsOnly=False,
                         bondCompare=rdFMCS.BondCompare.CompareAny, atomCompare=rdFMCS.AtomCompare.CompareElements)
    if Chem.rdMolDescriptors.CalcNumRings(pm) != Chem.rdMolDescriptors.CalcNumRings(cm) or \
       Chem.rdMolDescriptors.CalcNumAromaticRings(pm) != Chem.rdMolDescriptors.CalcNumAromaticRings(cm):
        return "ring_change", ""
    if res.numAtoms >= pm.GetNumHeavyAtoms() - 1 and res.numAtoms >= cm.GetNumHeavyAtoms() - 1:
        return "ring_change", ""  # a change inside the ring system that no acyclic cut can express
    return "multi_site", ""  # several separated changes the single-cut matching could not pair


def classify_step(parent, cand):
    """Coarse class, exact label, per-site classes and method for one step."""
    if parent == cand:
        return dict(coarse="no_edit", label=">>", sites=(), method="identical")
    try:
        pairs = mmp_edit(parent, cand)
    except Exception:
        pairs = None
    if pairs:
        sites = [classify_site(x, y) for x, y in pairs]
        coarse, siteset = combine(sites)
        label = " | ".join(f"{x}>>{y}" for x, y in pairs)
        return dict(coarse=coarse, label=label, sites=siteset, method="mmp")
    try:
        coarse, label = mcs_fallback(parent, cand)
    except Exception:
        return dict(coarse="unknown", label="", sites=(), method="failed")
    return dict(coarse=coarse, label=label, sites=(), method="mcs")


# ---------------- corpus run ----------------
def _load_extract():
    spec = importlib.util.spec_from_file_location("ex", os.path.join(HERE, "extract.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    return ex


def _fp(smi):
    return AllChem.GetMorganFingerprintAsBitVect(Chem.MolFromSmiles(smi), 2, 2048)


def trajectory_edits(ref, cands, tautomers=True):
    """Step-delta edits for one trajectory. cands: [(turn, smiles)] in call order."""
    seen, nodes = {}, []
    ref_c = canonical(ref, tautomers) if ref else None
    prior = [(ref_c, _fp(ref_c))] if ref_c else []
    ref_fp = prior[0][1] if prior else None
    for turn, smi in cands:
        c = canonical(smi, tautomers)
        if not c:
            continue
        if c in seen:
            nodes.append(dict(turn=turn, cand=c, kind="recheck", of=seen[c]))
            continue
        seen[c] = len(nodes)
        rec = dict(turn=turn, cand=c, kind="new", of="")
        if not prior:
            rec.update(coarse="unknown", label="", sites=(), method="no_reference", parent="", ambiguous=False)
        else:
            fc = _fp(c)
            sims = [DataStructs.TanimotoSimilarity(fc, pf) for _, pf in prior]
            top = max(sims)
            idx = max(i for i, s in enumerate(sims) if s == top)  # ties -> most recent
            parent = prior[idx][0]
            rec["ambiguous"] = sum(1 for s in sims if s >= top - 0.02) > 1
            step = classify_step(parent, c)
            rec.update(step, parent=parent)
            if ref_c:
                rec["cumulative"] = classify_step(ref_c, c)["coarse"]
            prior.append((c, fc))
        if not prior and False:
            pass
        nodes.append(rec)
        if ref_c is None:
            prior.append((c, _fp(c)))  # without a reference, later steps still get a parent (flagged unknown first step)
    return nodes


def main():
    ex = _load_extract()
    pp = ex.pp
    TR, OUT = ex.TR, ex.OUT
    runs = sorted(d for d in os.listdir(TR) if os.path.isdir(f"{TR}/{d}"))
    rows = []
    for run in runs:
        status = {t["task_id"]: t["status"] for t in json.load(open(f"{TR}/{run}/index.json"))["tasks"]}
        for task in open(f"{TR}/{run}/tasks.txt").read().split():
            calls = pp.parse(f"{TR}/{run}/transcripts/{task}.md")
            done = locals().get("done", 0) + 1
            if done % 50 == 0:
                print(run, "tasks", done, "rows", len(rows), flush=True)
            ref = ex.reference_smiles(calls)
            cands = ex.candidates(calls)
            if not cands:
                continue
            for n in trajectory_edits(ref, cands):
                rows.append(dict(run=run, task=task, status=status[task], turn=n["turn"], kind=n["kind"],
                                 coarse=n.get("coarse", ""), label=n.get("label", ""), sites="+".join(n.get("sites", ())),
                                 method=n.get("method", ""), cumulative=n.get("cumulative", ""),
                                 ambiguous=n.get("ambiguous", ""), parent=n.get("parent", ""), cand=n["cand"],
                                 has_reference=bool(ref)))
        print(run, len(rows), flush=True)
    with open(f"{OUT}/edits_v2.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print("rows", len(rows))


def self_test():
    cases = [
        ("CCOc1ccc(C)cc1", "CCOc1ccc(F)cc1", "swap_group"),            # methyl -> F
        ("CCOc1ccccc1", "CCOc1ccc(F)cc1", "add_halogen"),
        ("CCOc1ccccc1", "CCOc1ccc(C)cc1", "add_alkyl"),
        ("CCOc1ccccc1", "CCOc1ccc(O)cc1", "add_polar"),
        ("CCOc1ccc(Cl)cc1", "CCOc1ccc(F)cc1", "swap_halogen"),
        ("CCOc1ccc(C)cc1", "CCOc1ccccc1", "remove_group"),
        ("CCCc1ccccc1", "CCCC1CCCCC1", "ring_change"),                  # phenyl -> cyclohexyl
        ("CCOc1ccc(C)cc1", "CCOc1ccc(F)c(F)c1", "multi_site"),
        ("CCOc1ccccc1", "CCOc1ccccc1", "no_edit"),
    ]
    ok = 0
    for p, c, want in cases:
        got = classify_step(canonical(p, False), canonical(c, False))
        flag = "OK " if got["coarse"] == want else "XX "
        ok += got["coarse"] == want
        print(flag, want, got["coarse"], got["label"], got["method"])
    total = len(cases)

    def check(name, cond):
        nonlocal ok, total
        total += 1
        ok += bool(cond)
        print("OK " if cond else "XX ", name)

    # extra edit-class cases
    ring_in_core = classify_step(canonical("CCOc1ccccc1", False), canonical("CCOc1ccncc1", False))
    check("benzene->pyridine is ring_change", ring_in_core["coarse"] == "ring_change")
    two_h = classify_step(canonical("CCOc1ccccc1", False), canonical("CCOc1ccc(F)cc1C", False))
    check("two additions at H sites is multi_site", two_h["coarse"] == "multi_site")
    cf3 = classify_step(canonical("CCOc1ccccc1", False), canonical("CCOc1ccc(C(F)(F)F)cc1", False))
    check("add CF3 is add_halogen", cf3["coarse"] == "add_halogen")
    amide = classify_step(canonical("CCOc1ccccc1", False), canonical("CCOc1ccc(C(N)=O)cc1", False))
    check("add carboxamide is add_polar", amide["coarse"] == "add_polar")
    sat = classify_step(canonical("CCCc1ccccc1", False), canonical("CCCC1CCCCC1", False))
    check("phenyl->cyclohexyl is ring_change", sat["coarse"] == "ring_change")
    scaf = classify_step(canonical("CCOc1ccccc1", False), canonical("O=C(O)C1CCNCC1N", False))
    check("unrelated molecules give scaffold_change", scaf["coarse"] == "scaffold_change")

    # canonicalisation: salts, stereo, tautomer/protonation
    check("salt stripped", canonical("CCOc1ccccc1.Cl") == canonical("CCOc1ccccc1"))
    check("stereo ignored", canonical("C[C@H](O)c1ccccc1") == canonical("C[C@@H](O)c1ccccc1"))
    check("tautomer ignored", canonical("Oc1ccccn1") == canonical("O=c1cccc[nH]1"))
    check("protonation ignored", canonical("CC(=O)[O-]") == canonical("CC(=O)O"))
    check("invalid smiles gives None", canonical("not_a_smiles") is None)

    # trajectory behaviour: re-checks, step delta parent, missing reference
    ref, a, b = "CCOc1ccccc1", "CCOc1ccc(F)cc1", "CCOc1ccc(F)cc1C"
    nodes = trajectory_edits(ref, [(1, a), (2, b), (3, a)], tautomers=False)
    check("repeat submission is a recheck", [n["kind"] for n in nodes] == ["new", "new", "recheck"])
    check("second step's parent is the nearest earlier candidate", nodes[1]["parent"] == canonical(a, False))
    check("first step is measured against the reference", nodes[0]["parent"] == canonical(ref, False))
    nodes = trajectory_edits(None, [(1, a), (2, b)], tautomers=False)
    check("no reference: first edit unknown, later steps still get a parent",
          nodes[0]["coarse"] == "unknown" and nodes[1]["coarse"] != "unknown")
    check("coarse class is always in the vocabulary", all(n.get("coarse", "unknown") in COARSE_CLASSES for n in nodes))
    print(f"{ok}/{total}")


if __name__ == "__main__":
    self_test() if "--self-test" in sys.argv else main()
