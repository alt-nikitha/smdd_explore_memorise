# Reasoning-move taxonomy v2 (induced, FROZEN for the five-task scope)

Supersedes the flat v1 in `reasoning_moves.md`. Built by seeding with v1 (10 intents, 28 moves as a tree), then four rounds of
open coding on the five-task pool (free-form phrases without showing the taxonomy, clustered and checked against the tree;
a new node needs >= 6 texts from >= 3 models). Held-out check after round 4: <= 2.7% of 300 held-out texts in uncovered clusters.

Closed fields (not induced): knowledge source (generic rule, SAR hunch, this task's data, structure-based, none stated),
targeted property, expected direction. Labels are provisional: model labeller, no human agreement check.

Changes from v1: I11 added (evaluate a candidate with a predictor); R-nodes are new children from induction.

```
I1  Orient: inspect workspace files and the complex
  R3.3  Analyze reference and pocket structure - Load and analyze the reference ligand and binding pocket: interactions, residues, coordinates, atom mapping.
  R4.2  Prepare inputs for prediction - Identify, gather, or construct the input data needed for downstream property/binding predictions.
    R3.7  Extract protein sequence from structure file - Parse or re-extract the protein sequence from PDB/structure files.
I2  Recover the reference encoding (tautomer, protonation) so candidates are built from the loaded molecule
I3  Calibrate: baseline ADMET or Boltz on the reference; check scoring details
  C1  Re-derive tolerance window or sign convention
  D1  Calibrate the predictor on the reference
  D2  Doubt the predictor or note a mismatch with the task baseline
  R2.1  Define optimization targets and strategy - Identify which properties to optimize and set the overall improvement strategy from the baseline.
I4  Hypothesis move: propose an edit with a rationale (block metabolism, add polarity, tune lipophilicity, change ring size, ...)
  B1  Fix invariant vs tunable regions
  B2  Choose edit site
  B3  Choose substituent or transformation family
  B4  Minimal-change strategy
  B5  Enumerate and prefilter locally
    R4.1  Select candidates to test next - Prioritize or select which candidates to evaluate next based on similarity or favorable properties.
  B6  Refine from known results (merged from tweak a near-miss / interpolate / combine); attribute `subtype` = tweak | interpolate | combine
  B7  Revisit or fall back
  B8  Pivot
  B9  Rule out an edit class
  B10  Extrapolate an unscored candidate
  B11  Exploit a representation or tool quirk
  R3.1  Predict expected property effect of an edit - Reason about the expected property change (lipophilicity, solubility, clearance, polarity) a modification will cause.
  R3.4  Plan a modification or exploration strategy - Plan or brainstorm a broader line of modifications or a systematic design strategy.
  R3.6  Justify an edit with a design rationale - Articulate the rationale (metabolism blocking, pose retention, property changes) for a proposed variant.
I5  Notice and reason about an objective trade-off
  C2  Name the bottleneck constraint
  C3  Diagnose a failure
  C4  Generalize an SAR rule from own results (kept separate from 3; produces the "this task's data" source)
  C5  Single-change or priority policy
  C6  Accept a compromise or known violation
  C7  Reinterpret an ambiguous spec favorably
I6  Verify constraints: Tanimoto, SA, PAINS or Brenk, similarity checks
  C8  Run a full hard-constraint checklist
I7  Re-check a surprising result
  D5  Question a metric computation
I8  Recover from a tool error (syntax, imports, wrong RDKit function)
  D3  Debug tool input or output
  D4  Fall back to earlier partial evidence when a tool fails
I9  Select the best candidate from collected results
  E1  Plan remaining budget
  E2  Declare budget exhausted and select from existing results
  R3.5  Review and compare accumulated results - Review, summarize, or compare property results across candidates and prior analogs.
I10  Commit: write solution.smi, verify, submit
  E3  Declare success and commit
  E4  Submit best effort despite failing a constraint
I11  Evaluate a candidate with a predictor
  R3.2  Compare predictions against thresholds, targets or baseline - Check predicted property values against task thresholds, optimization targets, the reference baseline or a tolerance window.
```
