# Memorization vs exploration in SMDD-Bench lead optimization

Trajectory-level metrics that tell whether an agent explores (reads results and changes course) or memorizes (replays a routine that works whatever the task).

Data: public traces for 5 tasks (`smdd_004_` ABL1_11, CYP19A1_7, CYP1B1_4, Cathepsin_K_13, EGFR_17) × 7 models (Claude Sonnet 4.6, DeepSeek V3.2, Gemini 3.1 Pro, GPT-5.4, Kimi K2.5, MiniMax M2.7, Qwen 3.5) = 35 trajectories. Labels are model-generated and unchecked by humans, so the numbers are provisional.

## Metrics

Each trajectory is a graph of Decision, Hypothesis, Action, Observation, Measurement and Edit nodes, with feedback edges from a problem result to the next hypothesis.

| Axis | Metric | Definition | Result |
|---|---|---|---|
| Memorization | Script recurrence | Share of a trajectory's nodes covered by depth-1 WL subtrees that a model reuses on at least 3 tasks spanning at least 2 targets, against a label-shuffle baseline | Above baseline for 7 of 7 models on the whole graph |
| Memorization | Fingerprinting | 1-nearest-neighbour on a different task, by Jaccard overlap of WL subtrees (depth 0–3 combined); chance 14% | 71% whole graph, 63% errors hidden, 43% chemistry only |
| Exploration | Adaptation | Problem results whose next hypothesis targets the problem property ÷ all problem results (loose also counts site change, pivot, rule-out, diagnosis) | Strict 0.49 (0.38–0.90 per model), loose 0.54 |
| Exploration | Trajectory Vendi score | Effective number of distinct trajectories among a model's 5, from pairwise WL similarity; 1 = identical, 5 = all different | 2.4 (MiniMax) to 3.4 (Gemini) |

WL (Weisfeiler-Lehman) subtree: a node plus its neighbours out to depth h, with typed edges and labels. "Chemistry only" drops tool-call and observation nodes.

## Findings

- Every model repeats above baseline, under three different definitions of a script. The per-model order is not stable.
- Much of the recurrence is shared scaffolding common to all models, so fingerprinting stays well below 100%.
- Shuffling step order inside trajectories still fingerprints at about 33%, so part of the signal is frequency habits.
- The task shapes behaviour more than the model: seven models on one task have a Vendi of 2.9 of 7, while one model across five tasks reaches 48–68% of its maximum.
- Intervals are wide (e.g. 0.8 on 5 trajectories has a 95% interval of 0.38–0.96); per-model differences are mostly not distinguishable.

## Repository

| Path | Contents |
|---|---|
| `data/traces/` | Input traces |
| `data/analysis/graphs2.json` | Trajectory graphs |
| `analysis/build_graphs2.py` | Builds the graphs |
| `analysis/metrics.py` | Adaptation |
| `analysis/recurrence_wl.py` | Script recurrence |
| `analysis/vendi.py`, `similarity.py` | WL kernel, Vendi score, fingerprinting |
| `analysis/ci_data.py` | 95% intervals |
| `analysis/draw_trajectory_graph.py` | Trajectory graph figure |
| `analysis/make_metrics_deck.py` | Builds the deck |
| `deck/smdd-metrics-cmu.pptx` | Slide deck |

## Reproduce

From `analysis/`, with the venv at `data/.venv`:

```
../data/.venv/bin/python build_graphs2.py
../data/.venv/bin/python vendi.py
../data/.venv/bin/python ci_data.py
../data/.venv/bin/python draw_trajectory_graph.py ../data/analysis/graphs2.json \
    gemini_31_pro_med_full smdd_004_CYP1B1_4 <data-dir>/trajectory_graph.png
../data/.venv/bin/python make_metrics_deck.py <cmu-template.pptx> <data-dir> ../deck/smdd-metrics-cmu.pptx
```
