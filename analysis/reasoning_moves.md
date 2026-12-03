# Reasoning-move taxonomy (FROZEN v1)

Derived from `reasoning_moves_draft.md` (294 sampled reasoning texts). Frozen in the "Edit and freeze the reasoning-move taxonomy" ticket. Changes after this go through the labelling-agreement check (moves with Cohen's kappa < ~0.6 are merged or redefined).

A Decision node carries an **ordered list** of these moves plus the high-level intent (10-intent taxonomy in `FINDINGS.md`). Hypothesis moves must carry a **knowledge source**.

## A. Knowledge source (required on hypothesis moves)

| Value | Lens | Meaning |
|---|---|---|
| generic rule | prior-leaning | General medicinal-chemistry rule, no reference to this task |
| SAR hunch | prior-leaning (revisit after same-target control) | Chemotype-specific intuition |
| this task's data | task-grounded | Cites results observed earlier in this run |
| structure-based | task-grounded | Reasons from pocket contacts or the PDB |
| none stated | neutral | Edit proposed with no justification |

The prior-leaning / task-grounded split is a **reading lens**, not the metric. The metric is recurrence across tasks that differ.

## B. Search moves

1. Fix invariant vs tunable regions
2. Choose edit site
3. Choose substituent or transformation family
4. Minimal-change strategy
5. Enumerate and prefilter locally
6. **Refine from known results** (merged from tweak a near-miss / interpolate / combine); attribute `subtype` = tweak | interpolate | combine
7. Revisit or fall back
8. Pivot
9. Rule out an edit class
10. Extrapolate an unscored candidate
11. Exploit a representation or tool quirk

## C. Constraint handling

1. Re-derive tolerance window or sign convention
2. Name the bottleneck constraint
3. Diagnose a failure
4. Generalize an SAR rule from own results (kept separate from 3; produces the "this task's data" source)
5. Single-change or priority policy
6. Accept a compromise or known violation
7. Reinterpret an ambiguous spec favorably
8. Run a full hard-constraint checklist

## D. Predictor trust and tooling

1. Calibrate the predictor on the reference
2. Doubt the predictor or note a mismatch with the task baseline
3. **[mechanical]** Debug tool input or output
4. Fall back to earlier partial evidence when a tool fails
5. **[mechanical]** Question a metric computation

## E. Budget and stopping

1. Plan remaining budget
2. Declare budget exhausted and select from existing results
3. Declare success and commit
4. Submit best effort despite failing a constraint

Cross-cutting: **self-correction**.

## Rules

- Moves tagged **[mechanical]** are excluded from adaptation (like mechanical errors); all others, including D and E, count.
- Labelling: a model labels texts with this fixed taxonomy; validated against ~100 hand-labelled stratified texts (user labels, model labels separately, compare). Corpus-wide labelling only after the agreement check passes; start on a sample.
