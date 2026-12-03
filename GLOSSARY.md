# SMDD Memorization vs Exploration

Research on how LLM agents behave on SMDD-Bench tasks: measuring whether they replay memorized behavior or explore, and improving the agent harness in light of that.

## Language

**Trajectory graph**:
A directed graph of one agent run on one task. Nodes are tool calls, decisions, errors and outcomes; edges are temporal order and data dependencies.
_Avoid_: trace graph, run graph

**Decision node**:
A trajectory-graph node recording a choice the agent made, labelled with a high-level intent from a fixed taxonomy plus finer reasoning moves.
_Avoid_: reasoning step, thought

**Action node**:
A trajectory-graph node for one tool call the agent makes.
_Avoid_: step, call

**Observation node**:
A trajectory-graph node for what a tool call returned, including any error and its class.
_Avoid_: result, output

**Edit node**:
A trajectory-graph node for the structural change from the reference ligand to a candidate, carrying an exact label (`removed>>added`) and a coarse class.
_Avoid_: modification, mutation

**Reasoning move**:
A fine-grained decision within a Decision node, such as re-deriving a constraint, diagnosing a near-miss, or choosing where on the molecule to edit.
_Avoid_: thought, sub-step

**Mechanical error**:
An error caused by the tool environment rather than the task, such as lost state, a hallucinated library function, or a missing import.
_Avoid_: bug, crash

**Task-level feedback**:
An Observation about the chemistry itself, such as a violated constraint or a property missing its target; the only feedback adaptation is computed from.
_Avoid_: failure, error

**Dependency edge**:
A trajectory-graph edge from an observation (tool result or error) to the later call or decision that uses it.
_Avoid_: causal edge, data flow

**Motif**:
A trajectory subgraph that recurs, under approximate matching, across many runs.
_Avoid_: pattern, template

**Script**:
A motif that recurs across tasks whose specifications differ, signalling replayed rather than task-derived behavior.
_Avoid_: playbook, routine

**Script recurrence**:
The memorization axis: how much of a trajectory graph is covered by scripts.
_Avoid_: memorization score

**Adaptation**:
The exploration axis: how much a trajectory graph branches in response to observations, as carried by dependency edges.
_Avoid_: exploration score

**Same-target control**:
The set of Lead Optimization tasks sharing one target but differing in objectives; the middle recurrence tier, a stricter test than cross-target recurrence.
_Avoid_: sibling tasks

**Same-task repeat control**:
Repeated runs of one model on one task; the strictest recurrence tier, where only run-to-run variation differs. It shows self-consistency, not memorization by itself.
_Avoid_: rerun baseline

**Harness mode**:
The opt-in configuration of the agent harness whose structural interventions are each switchable on their own; the default harness is untouched.
_Avoid_: new harness, v2

**Hypothesis record**:
A structured statement the agent registers before testing an edit (the edit, the targeted property, the expected direction, the knowledge source), later updated with what the result showed.
_Avoid_: plan, note

**Constraint ledger**:
A structured account of each objective's standing against the reference and the target (met, near-miss, violated), which makes task-level feedback unambiguous.
_Avoid_: scoreboard, report

**Run-local ledger**:
A record, kept within one run only, of the edits already tried and how they turned out; never carried across tasks.
_Avoid_: memory, history

**Hygiene control**:
An intervention that removes mechanical errors, included only so its effect can be separated from the other interventions' effects on the two axes.
_Avoid_: bugfix

**Trigger motif**:
The motif an intervention is meant to break or support; an intervention whose trigger motif is not found in the corpus is demoted to optional.
_Avoid_: target pattern

**Measurement reactivity**:
The risk that a harness change moves the metric by changing how behavior is recorded, not the behavior itself; avoided by scoring every mode from the transcript alone.
_Avoid_: gaming

**Surrogate tool**:
A stand-in for a benchmark tool that presents the same observable interface to the agent but computes its answer cheaply, so harness changes can be exercised without the real tool.
_Avoid_: mock, fake

**Validation arm**:
One harness configuration compared in the validation run: the default, the full mode, or a single intervention switched on alone.
_Avoid_: condition, variant

**Coarse edit class**:
One of a small fixed set of values naming what kind of change an Edit node records (for example add halogen, swap group, ring change, multi-site); the level at which edit recurrence is matched and gated.
_Avoid_: edit type, edit category

**Step delta**:
The structural change from a candidate to the nearest earlier candidate it was most plausibly derived from; what the agent did in that step, as opposed to the cumulative change from the reference ligand.
_Avoid_: incremental edit
