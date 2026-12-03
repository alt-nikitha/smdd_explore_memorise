# Draft reasoning-move taxonomy (NOT frozen)

Method: open coding by reading a stratified sample of 294 longer reasoning texts (the assistant's per-turn explanation), 42 per model, balanced across early/mid/late phase and pass/fail (`data/analysis/long_reasoning_sample.json`, gitignored). Roughly 196 of the 294 were read closely; the rest were skimmed and counted with keyword cues. Quotes are verbatim, trimmed. Sample caveat: Claude, Kimi and MiniMax write short per-turn explanations, so their texts came from a lower length filter (150 characters instead of 350).

A Decision node carries an **ordered list** of these moves, plus the high-level intent (10-intent taxonomy in `FINDINGS.md`). Hypothesis moves must carry a **knowledge source** (axis A).

## A. Knowledge source (attribute, required on hypothesis moves)

| Value | Meaning | Example |
|---|---|---|
| generic rule | Cites a general medicinal-chemistry rule, no reference to this task | "BBB penetration is favored by MW < 450, LogP 2-3, TPSA < 60-70" |
| SAR hunch | A chemotype-specific intuition | "The methyl ester is likely metabolically labile" |
| this task's data | Cites results observed earlier in this run | "fluorinated or longer-chain ethers are consistently causing major HERG liability" |
| structure-based | Reasons from pocket contacts or the PDB | "a hinge H-bond to Met104 ... the heteroaromatic core and at least one oxygen should stay intact" |
| none stated | The edit is proposed with no justification | "Test ADMET for hydroxymethyl modification." |

## B. Search moves (what the agent does next in chemical space)

1. **Fix invariant vs tunable regions**: decide which groups must stay (from pocket contacts or scaffold analysis) and which are handles. "the hinge-binding aza core should remain unchanged ... the morpholine oxygen looks more solvent-exposed"
2. **Choose edit site**: pick the position to modify. "What if the fluorine is at a different position on the ring?"
3. **Choose substituent or transformation family**: halogen, polar group, deletion, extension, ring swap. "replace the CF3 with a polar group (cyano, OCF3, SO2CH3)"
4. **Minimal-change strategy**: make the smallest change that preserves similarity and binding. "The Tanimoto similarity requirement is really the bottleneck. I need very conservative modifications."
5. **Enumerate and prefilter locally**: generate a library and filter by similarity, physchem, SA and alerts before spending budget. "filtering them for similarity, physicochemical limits, synthetic accessibility, and structural alerts before spending ADMET/Boltz budget"
6. **Tweak a near-miss**: small variation on a candidate that just failed. "close to 0.7 ... Maybe I can try one more variation that might push it over."
7. **Interpolate**: aim between two known results. "a particularly promising 'middle ground' analog ... between the CH2OH analog and the reference"
8. **Combine or hybridize** two partial wins. "a 'hybrid' analog that combines the best ADMET-improving edit ... with the strongest binding-improving terminal aryl pattern"
9. **Revisit or fall back**: return to an earlier candidate or revert an edit. "Looking back at my ADMET results, I have one more option"
10. **Pivot**: abandon the current direction. "I need to think differently."
11. **Rule out an edit class**: dismiss a whole family from filters or failures. "the fluoroallyl compounds are out. The SA scores are all above 4.5"
12. **Extrapolate an unscored candidate** from observed trends once the budget is gone. "use the observed SAR ... to estimate an unscored 'sweet spot' analog and then validate its binding with Boltz"
13. **Exploit a representation or tool quirk**. "A promising loophole is protonation state ... Boltz and ADMET both read the exact SMILES protonation state"

## C. Constraint handling

1. **Re-derive tolerance window or sign convention**. "decrease by at least 0.3 ... target is <= 0.1691. But what does 'decrease' mean?"
2. **Name the bottleneck constraint**. "I'm feeling very boxed in by these constraints."
3. **Diagnose a failure**: which constraint, by how much, why. "hERG 0.442, higher ... It looks like the CO group on the phenyl ring is causing problems."
4. **Generalize an SAR rule from own results**. "Lower LogP -> lower clearance. Higher LogP -> higher clearance."
5. **Single-change or priority policy**. "double modifications are completely off the table"
6. **Accept a compromise or known violation**. "The tiny differences might be acceptable given model uncertainty."
7. **Reinterpret an ambiguous spec favorably**. "the task says 'affinity_probability_binary > 0.7' (not specifying which one), there's a reasonable interpretation that it meets the requirement"
8. **Run a full hard-constraint checklist**. "MW ✓ LogP ✓ TPSA ✓ ... Boltz binding prob = 0.978 ✓"

## D. Predictor trust and tooling

1. **Calibrate the predictor on the reference**. "Perfect! The baseline values match exactly." / "The Boltz reference run reproduces the provided baseline well, so I can trust the affinity scale."
2. **Doubt the predictor or note a mismatch with the task baseline**. "The baseline affinity from Boltz is -1.0283, not -1.3755 as stated in the task."
3. **Debug tool input or output**. "No affinity file found ... I formatted [pocket_residues] as an array of objects"
4. **Fall back to earlier partial evidence when a tool fails**. "I know from call 1 that the reference ligand has affinity_probability_binary=0.81"
5. **Question a metric computation** (e.g. SA with or without explicit Hs).

## E. Budget and stopping

1. **Plan remaining budget**. "I have one remaining structure call, so I'm going to use it on a 'hybrid' analog"
2. **Declare budget exhausted and select from existing results**. "I've exhausted the ADMET screening budget."
3. **Declare success and commit**. "All constraints are satisfied! Let me write the solution."
4. **Submit best effort despite failing a constraint**. "none of my tested compounds have achieved a binding probability > 0.7 ... submit the best"

Cross-cutting: **self-correction** ("Wait, I need to re-examine the requirements").

## Rough prevalence (keyword cues, % of the 42 texts per model; NOT hand labels)

Source `data/analysis/move_cue_prevalence.json`. Cues are crude regexes; treat the differences as hints of style, not measurements.

| Cue | Claude | DeepSeek | Gemini | GPT-5.4 | Kimi | MiniMax | Qwen |
|---|---|---|---|---|---|---|---|
| generic rule | 2 | 12 | 21 | 2 | 2 | 0 | 5 |
| SAR hunch | 10 | 14 | 19 | 36 | 10 | 5 | 7 |
| this task's data | 2 | 12 | 17 | 14 | 7 | 10 | 12 |
| structure-based | 7 | 14 | 29 | 26 | 5 | 12 | 17 |
| minimal change | 0 | 12 | 10 | 43 | 0 | 7 | 0 |
| near-miss tweak | 2 | 14 | 17 | 10 | 10 | 5 | 12 |
| pivot | 0 | 24 | 19 | 0 | 0 | 2 | 5 |
| extrapolate unscored | 0 | 5 | 2 | 7 | 0 | 0 | 2 |
| re-derive tolerance | 40 | 48 | 64 | 19 | 45 | 26 | 88 |
| compromise / accept | 0 | 12 | 21 | 24 | 12 | 10 | 5 |
| ambiguity reinterpretation | 0 | 10 | 0 | 0 | 0 | 0 | 0 |
| success declaration | 24 | 14 | 2 | 2 | 17 | 21 | 26 |
| predictor doubt / mismatch | 0 | 5 | 2 | 0 | 0 | 0 | 5 |
| budget talk | 2 | 24 | 10 | 38 | 26 | 5 | 7 |
| self-correction | 5 | 38 | 21 | 0 | 12 | 0 | 19 |

Style signatures visible even in this rough count: GPT-5.4 plans in advance (minimal-change, budget, structure-based; no self-corrections); DeepSeek thinks aloud (pivots, "wait", ambiguity reinterpretation); Qwen re-derives tolerance windows constantly (88%); Gemini mixes generic rules and structure-based reasoning; Claude mostly verifies and declares success.

## Open points for the freezing session

- Which moves are really separate (B6 near-miss vs B7 interpolate vs B8 combine; C3 diagnose vs C4 generalize)?
- Which axis-A values should count as memorization-leaning ("generic rule", "SAR hunch") versus adaptation-leaning ("this task's data", "structure-based")?
- Should D (predictor trust and tooling) and E (budget and stopping) live in the Decision taxonomy, or stay in Action/Observation attributes and the harness-design work?
- Labelling method for the full corpus: model labels checked against about 100 hand-labelled texts.
