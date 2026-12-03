# Corpus extraction findings (feeds the graph-schema decision)

Source: 2380 Lead Optimization transcripts (7 runs x 340 tasks). Code: `analysis/extract.py` (run with `data/.venv/bin/python`, rdkit; about 62 min). Outputs (gitignored, in `data/analysis/`): `errors.csv`, `edits.csv`, `reasoning_sample.jsonl`, `summary.json`.

## (a) Empirical error taxonomy (9,862 classified errors)

Classes are derived from the real exception text and from whether the failing name was defined in an earlier call.

| Class | Total | What it is |
|---|---|---|
| state_not_persisted | 2588 | NameError on a name defined in an earlier python call; the agent assumed state persists between calls |
| api_hallucination_rdkit | 2032 | non-existent RDKit attribute (e.g. `Descriptors.MolTPSA`, `rdMolDescriptors.CalculateTPSA`) |
| import_error | 1672 | missing or wrong module (`IPython`, `sascorer` path, `biopython`, removed Bio APIs) |
| budget_exceeded | 1557 | tool called after ADMET/Boltz budget was spent |
| submit_before_write | 360 | `submit` before `solution.smi` exists (DeepSeek 232, Qwen 117) |
| tool_argument_error | 245 | malformed tool arguments (mostly MiniMax, Kimi) |
| undefined_name / forgot_import | 226 | plain typos or missing imports |
| other (TypeError, ValueError, Attribute, ...) | ~1100 | long tail |

Per-model signatures differ a lot (the table in the issue comment has counts): Qwen is dominated by RDKit API hallucination (1410), Kimi and Claude by state loss (888, 745), MiniMax by import errors and budget overruns, GPT-5.4 has almost no errors (about 118 total).

## (b) Edit-operation extractor

Edit = matched-core diff between the reference ligand and a candidate SMILES sent to ADMET or Boltz, written as `removed>>added` side chains (`*` marks the attachment point), e.g. `>>*F` (add fluorine), `*Cl>>*F` (Cl to F swap).

- Reference ligand recovered for 2065 of 2380 trajectories (86.8%); 26,303 candidate edits; 24,115 non-trivial.
- 4,977 distinct edits. The top 5 cover 24% and the top 50 cover 51%.
- The top edits are `>>*C` (add methyl), `>>*F`, `>>*O`, `*C>>` (remove methyl), `>>*F.*F`. Each appears in all 7 models and 23 to 25 of the 25 targets.
- Final evaluated candidates show the same ranking (add methyl 136, add OH 128, add F 128, remove methyl 85).
- Accuracy spot-check (8 random edits plus 3 empty-edit cases): about 60 to 70% read as correct. Failure modes: ring-saturation or aromaticity changes (phenyl to cyclohexyl) come out as the empty edit `>>` (335 cases, excluded above); a shifted substituent can be reported as a multi-fragment edit. Needs a better scheme (matched molecular pairs with a proper fragmenter) before use in the metric.
- Caution for the metric: recurrence of "add F" or "add methyl" is expected from ordinary medicinal chemistry. Edit recurrence only signals memorization when the objective does not call for it, which is what the same-target control is for.

## (c) Reasoning sample (172 texts, stratified by run x early/mid/late x pass/fail)

Candidate fine-grained decision categories induced by reading the sample. Intent, plus an attribute triple for hypothesis moves (edit, targeted property, expected direction):

1. Orient: inspect workspace files and the complex.
2. Recover the reference encoding (tautomer, protonation) so candidates are built from the loaded molecule.
3. Calibrate: baseline ADMET or Boltz on the reference; check scoring details (e.g. SA with or without Hs).
4. Hypothesis move, with the rationale in the text: block metabolism to lower clearance or CYP3A4; add polarity (HBD, hydroxymethyl, methoxyamide) to lower BBB or raise solubility; tune lipophilicity (CH2F vs CF3, LogP); change ring size or saturation to reduce hERG; reduce HBD or size to lower PPB.
5. Notice and reason about an objective trade-off (e.g. BBB wants higher LogP, clearance wants lower).
6. Verify constraints: Tanimoto >= 0.7, SA, PAINS or Brenk, similarity checks of the best candidates.
7. Re-check a surprising result (double-check SMILES, re-test).
8. Recover from a tool error (syntax, imports, wrong RDKit function).
9. Select the best candidate from collected results.
10. Commit: write `solution.smi`, verify, submit.

The "targeted property" and "expected direction" attributes are the fine-grained information that separates hypothesis moves, and are where cross-task scripts would show.
