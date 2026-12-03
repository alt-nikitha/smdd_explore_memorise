# Spec: memorization vs exploration metric and opt-in harness mode

Scope: SMDD-Bench Lead Optimization. Language is defined in `GLOSSARY.md`. Each decision lives in its ticket on the map "Map: memorization vs exploration metric and harness mode"; this document assembles them. Where this spec and a ticket disagree, the later ticket wins (the edit-representation ticket refines the coarse edit classes named in the schema ticket).

Two parts: **A. the metric**, **B. the opt-in harness mode**. Implementation is out of this spec.

## Constraints

- Task-agnostic memorization: no compound databases. Memorization is recurring trajectory subgraphs (scripts) across tasks that differ.
- No temperature or sampling changes. Prompt changes must be non-trivial. The default harness stays untouched; new behavior is opt-in.
- No pass-rate claims; real Boltz runs are not used. LLM access for validation is river.AI (open-weight models only).
- Only Lead Optimization is in scope.

## Pre-conditions still open

1. **Human agreement check on the labeller** (about 60 independently labelled texts, per-move kappa; protocol in the "Independently label 60 texts for per-move kappa" ticket). Until done, all intent, move and knowledge-source labels are provisional and every report carries the banner "labels provisional, no human agreement check".
2. **Numeric thresholds for the harness pilot gate** (surrogate responsiveness, completion rate, flag exercise). Fix them in writing before the pilot is run.

---

## A. The metric

### A1. Trajectory graph
- One graph per (model, task).
- Nodes: **Decision** (one of 10 intents plus an ordered list of reasoning moves from the frozen taxonomy in `analysis/reasoning_moves.md`; hypothesis moves require a knowledge source), **Action** (one tool call), **Observation** (tool result, carrying the mechanical error class if any), **Edit** (see A2).
- Edges: temporal; structural (Decision proposes Edit, Edit evaluated by Action, Action returns Observation); dependency (Observation to the Decision that uses it; model-labelled, hand-checked on a sample; token-reuse heuristic kept as a baseline).
- Mechanical errors stay in the graph; task-level feedback is the only feedback adaptation is computed from.

### A2. Edit representation
- **Coarse edit class**, about ten values: add alkyl, add halogen, add polar group, remove group, swap halogen, swap group, ring change, scaffold change, multi-site, no edit. Multi-site edits carry the set of per-site classes (three or more collapse to multi-site).
- **Exact label** `removed>>added`, reported but not gated.
- Extractor: rebuilt on RDKit `rdMMPA` with a maximum-common-substructure fallback; the old core-diff extractor is kept as a comparison.
- Each Edit node records the **step delta** against the nearest earlier candidate (highest Tanimoto, ties to the most recent), plus the cumulative delta against the reference as an attribute. Motif matching uses the step delta. Ambiguous parents are flagged.
- Candidates are compared after canonicalisation ignoring stereochemistry, tautomer and protonation, with salts stripped. Resubmitting the same canonical molecule is a re-check, not a new Edit.
- No recoverable reference (13.2% of the public corpus): Edit class "unknown", excluded from edit-dependent matching, share reported per model.
- Gate: the coarse class must be at least 90% correct on 100 hand-checked edits (stratified across models and targets) before any edit-dependent result is published.
- Noise check: corrupt coarse classes at the measured error rate, rerun the recurrence comparison, and require the validity calls in A5 to be unchanged.

### A3. The two axes
- **Script recurrence** = script nodes / chemistry-bearing nodes, per trajectory. Mechanical-error recovery and boilerplate are excluded from the denominator; the mechanical-error share is reported separately.
- A **script** is a motif that recurs within one model's runs in at least k tasks spanning at least 2 targets.
- Recurrence tiers, reported separately: cross-target (main), same-target control, same-task repeat control (n/a on public traces; computed only in the harness validation).
- **Adaptation** = responsive feedback events / feedback events. Responsive means the downstream Decision or Edit changes course (new edit site, a diagnose or abandon-direction move, or an edit not already proposed) rather than repeating or committing. Undefined without feedback; the excluded count is reported per model and target.
- Both are per-trajectory fractions, reported with trajectory length (terciles) and aggregated per (model, target) with a bootstrap over tasks. Two axes, no composite.

### A4. Motif mining
- Two layers: the **chemistry layer** (Decision, Edit, and Actions/Observations tied to candidates) feeds the metric; the **full graph** (including mechanical and budget nodes) is mined separately as a harness-design diagnostic and never enters the metric.
- A motif is a connected subgraph of 3 to 6 nodes, matched on node kind, intent and coarse edit class; fine moves and knowledge source are soft attributes marking a "strong" match. Matching tolerates one node substitution or skip. Results are reported at the coarse and fine levels.
- Custom frequent-subgraph miner, one model at a time; Weisfeiler-Lehman kernel as an independent cross-check.
- Default k = 10, with a sweep over k = 5, 10, 20; k is calibrated against the shuffled nulls (A5).
- One pilot model first (all 340 tasks), then all 7. Each script is reported with its objective diversity as a reading aid, not a filter.

### A5. Validation protocol (thresholds fixed before the pilot is run)
1. **Gradient check**: per model, script recurrence on matched same-target pairs versus cross-target pairs, equal task counts, bootstrap CI over tasks; a model passes if the CI excludes zero in the expected direction.
2. **Shuffled nulls**, 1,000 permutations per model: (a) task-label shuffle, (b) objective shuffle within target, (c) intra-trajectory label shuffle. Report observed against the null's 95th percentile. k is the smallest value at which the null script share is at most 5% of chemistry nodes.
3. **Valid only if all hold**, on the pilot and again at scale: gradient passes in at least 5 of 7 models at the coarse level; observed recurrence exceeds the 95th percentile of nulls (a) and (c) in those models; WL cross-check Spearman rho at least 0.5; conclusions hold across the k sweep and do not flip between coarse and fine labels. A failure is reported as a failure.
4. **Leaderboard**: no validity criterion depends on it. Report a descriptive scatter of the 7 models, and a within-model passed-versus-failed check controlling for length, mechanical-error share and budget use. No causal claim.
5. **Reporting**: coarse and fine levels, provisional-labels banner, one run per (model, task) so uncertainty reflects task sampling only, phrased as "consistent with", not "demonstrates".

---

## B. The opt-in harness mode

### B1. Purpose
Shift the two axes toward more task-derived behavior (script recurrence down, adaptation up). No pass-rate claim. The default harness is untouched.

### B2. Interventions (four independent flags; the mode is all on)

| Flag | Role | Change | Predicted effect | Trigger motif (provisional until mining) |
|---|---|---|---|---|
| Hypothesis record | primary | Before each ADMET or Boltz call the agent registers edit, targeted property, expected direction and knowledge source; after the result it registers an update | adaptation up; recurrence flat or down | prior-sourced hypothesis scripts |
| Constraint ledger | primary | Tool returning per-objective standing against reference and target (met, near-miss, violated) | adaptation up; recurrence flat | feedback events that go unused |
| Run-local ledger | primary | Edits already tried in this run and their outcomes; a new edit must name its difference | recurrence down; within-task edit diversity up; adaptation flat | recurring edit-sequence scripts |
| Hygiene control | control | One fix for mechanical errors (persistent Python state plus an RDKit API lookup) | neither axis moves beyond freed budget | state-loss and API-hallucination loops |

Rules:
- Predictions are falsifiable: an intervention whose predicted axis does not move in validation is dropped.
- An intervention whose trigger motif is absent from the mined corpus is demoted to optional.
- No cross-task memory (conflicts with the task-agnostic constraint).
- The metric never reads harness-supplied fields. Both modes are scored from the transcript by the same labeller. Disagreement between the fields and the labeller is reported as a reactivity check.
- Considered and rejected: budget and stopping scaffolds (no axis to explain them; budget overruns are mechanical); forced multi-start diversity (overlaps the run-local ledger).

### B3. Surrogate tools
- Only Boltz is a surrogate. It keeps the exact tool interface: arguments, JSON shape, budget counter, error and budget-exceeded messages.
- `binding_probability` and `affinity_pred_value` are a deterministic function of the canonical SMILES (Tanimoto to the reference plus RDKit descriptor terms such as logP, size, HBD), smooth and bounded; the same molecule returns the same answer.
- A hidden, bounded, undisclosed per-task perturbation, seeded by task id, so the best edits differ between tasks. Without it one recipe works everywhere and the surrogate rewards scripts.
- CIF files are placeholders at the real paths. Structure-based moves are reported as "not testable on the surrogate" and excluded from comparisons.
- ADMET is real: `admet-ai==1.4.0` on CPU.

### B4. Validation plan
- Models: Kimi K3 and Qwen 3.8 on river.AI, chosen for contrasting mechanical-error signatures.
- Tasks: 5 targets x 8 tasks = 40, keeping the same-target structure.
- Arms: default, full mode, and each flag alone. Default and full get 3 repeats, single-flag arms 1 run: 10 runs per (model, task), 800 in total. The repeats yield the same-task repeat control and the run-to-run spread (river.AI has no seed).
- Claim: paired within-model differences only (same model, same tasks, same surrogate). No comparison with public-trace levels; no pass-rate claim.
- Recurrence: scripts mined from the same model's default-arm runs, with k rescaled and calibrated by the shuffled nulls. Public-corpus scripts are not reused.
- **Pilot gate** before the 800 runs: one model, a few tasks, default versus full. It checks that surrogate outputs move with edits, that default runs mostly complete and submit, and that every flag is exercised (thresholds are a pre-condition above).

## Out of scope
Task types other than Lead Optimization; temperature and sampling changes; compound-database memorization; pass-rate claims backed by real Boltz runs.
