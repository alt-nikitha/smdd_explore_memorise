"""Build the metrics slides in the CMU template (python-pptx). Data: JSON files written by the dashboard data build.
Usage: ../data/.venv/bin/python make_metrics_deck.py <template.pptx> <data_dir> <out.pptx>"""
import copy, json, sys
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.util import Inches, Pt

TPL, D, OUT = sys.argv[1], sys.argv[2].rstrip("/") + "/", sys.argv[3]
J = lambda n: json.load(open(D + n))
CI = J("ci.json")
BLUE, GOLD, GREY, INK = RGBColor(0x00, 0x33, 0x7F), RGBColor(0xAA, 0x66, 0x00), RGBColor(0xBA, 0xBA, 0xBA), RGBColor(0x40, 0x40, 0x40)
SHORT = {"Claude Sonnet 4.6": "Claude", "DeepSeek V3.2": "DeepSeek", "Gemini 3.1 Pro": "Gemini", "GPT-5.4": "GPT-5.4",
         "Kimi K2.5": "Kimi", "MiniMax M2.7": "MiniMax", "Qwen 3.5": "Qwen"}

prs = Presentation(TPL)
for sid in list(prs.slides._sldIdLst):                      # drop the template's own slides, keep masters and layouts
    prs.part.drop_rel(sid.rId)
    prs.slides._sldIdLst.remove(sid)
L = {l.name: l for l in prs.slide_layouts}


def new(layout, notes=None):
    s = prs.slides.add_slide(L[layout])
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    return s


def put(slide, idx, text, size=None, bold=None):
    ph = next(p for p in slide.placeholders if p.placeholder_format.idx == idx)
    tf = ph.text_frame
    lines = text if isinstance(text, list) else [text]
    tf.text = lines[0]
    for extra in lines[1:]:
        tf.add_paragraph().text = extra
    for para in tf.paragraphs:
        for r in para.runs:
            if size: r.font.size = Pt(size)
            if bold is not None: r.font.bold = bold
    return ph


def clear_unused(slide, keep):
    for p in list(slide.placeholders):
        if p.placeholder_format.idx not in keep and p.placeholder_format.idx != 12:
            p._element.getparent().remove(p._element)


from lxml import etree
_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"


def add_errbars(ser, triples):
    """triples: [(estimate, lo, hi)] per category -> custom plus/minus error bars on a bar series."""
    def lit(vals):
        pts = "".join(f"<c:pt idx='{i}'><c:v>{v:.4f}</c:v></c:pt>" for i, v in enumerate(vals))
        return f"<c:numLit><c:formatCode>General</c:formatCode><c:ptCount val='{len(vals)}'/>{pts}</c:numLit>"
    plus = [max(0, h - e) for e, l, h in triples]; minus = [max(0, e - l) for e, l, h in triples]
    xml = (f"<c:errBars xmlns:c='{_C}' xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main'><c:errBarType val='both'/><c:errValType val='cust'/><c:noEndCap val='0'/>"
           f"<c:plus>{lit(plus)}</c:plus><c:minus>{lit(minus)}</c:minus>"
           "<c:spPr><a:ln w='12700'><a:solidFill><a:srgbClr val='404040'/></a:solidFill></a:ln></c:spPr></c:errBars>")
    el = etree.fromstring(xml)
    ser.insert(list(ser).index(ser.find(f"{{{_C}}}cat")), el)


def bars(slide, cats, series, colors, title_note, maxv, fmt="0.00", labels=True, side=None, label_idx=None, errs=None):
    cd = CategoryChartData(); cd.categories = cats
    for name, vals in series: cd.add_series(name, vals)
    ph = next(p for p in slide.placeholders if p.placeholder_format.idx == 2)
    ch = ph.insert_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, cd).chart
    ch.has_legend = True; ch.legend.position = XL_LEGEND_POSITION.TOP; ch.legend.include_in_layout = False; ch.legend.font.size = Pt(11)
    va = ch.value_axis; va.maximum_scale = maxv; va.minimum_scale = 0; va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = RGBColor(0xE0, 0xE0, 0xE0); va.tick_labels.font.size = Pt(10)
    va.tick_labels.number_format = "0" if maxv > 1 else "0.0"; va.tick_labels.number_format_is_linked = False
    ch.category_axis.tick_labels.font.size = Pt(11)
    pl = ch.plots[0]; pl.gap_width = 60; pl.overlap = -5
    for si, (s, c) in enumerate(zip(pl.series, colors)):
        s.format.fill.solid(); s.format.fill.fore_color.rgb = c; s.invert_if_negative = False
        if labels and (label_idx is None or si in label_idx):
            s.data_labels.show_value = True; s.data_labels.number_format = fmt; s.data_labels.number_format_is_linked = False
            s.data_labels.font.size = Pt(9); s.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    for si, tri in (errs or {}).items():
        add_errbars(pl.series[si]._element, tri)
    if side:
        for shp in slide.shapes:
            if shp.has_chart: shp.width = Inches(6.35)
        tb = slide.shapes.add_textbox(Inches(9.0), Inches(2.93), Inches(3.65), Inches(3.5))
        tf = tb.text_frame; tf.word_wrap = True
        first = True
        for kind, text in side:
            para = tf.paragraphs[0] if first else tf.add_paragraph(); first = False
            run = para.add_run(); run.text = text
            run.font.size = Pt(12 if kind != "formula" else 13); run.font.name = "Open Sans"
            run.font.bold = kind in ("head", "formula"); run.font.color.rgb = BLUE if kind in ("head", "formula") else INK
            para.space_after = Pt(6 if kind != "head" else 2)
    return ch


def cell(c, text, bold=False, fill=None, color=INK, right=False):
    c.text = str(text); p = c.text_frame.paragraphs[0]
    p.alignment = 3 if right else 1
    for r in p.runs: r.font.size = Pt(12); r.font.bold = bold; r.font.color.rgb = color
    c.fill.solid(); c.fill.fore_color.rgb = fill or RGBColor(0xFF, 0xFF, 0xFF)


# 1 title
s = new("Title Slide", "Five-task pilot of the memorization and exploration metrics: 7 models, 35 trajectories, 1,296 reasoning steps. Labels come from a model labeller (Kimi-K3) with no human check, so every number is provisional.")
put(s, 1, "Memorization and exploration metrics", 36); put(s, 2, "DECEMBER      2026")
put(s, 3, "SMDD-Bench lead optimization · five-task pilot · 7 models · 35 trajectories", 18)

# 2 intuition
s = new("Two-Column", "Memorization is the agent replaying a routine that does not depend on the problem. Exploration is the agent reading its tool results and changing course. The two are measured separately because an agent can do both.")
put(s, 2, "What we want to measure", 36); put(s, 3, "Memorization", None, True); put(s, 4, "Exploration", None, True)
put(s, 1, "The agent follows a routine it has learned, whatever the task asks. The same steps turn up on different problems, and you can tell which model it is from how it moves.", 16)
put(s, 5, "The agent reads what its tools return and changes course. Its runs differ from each other, and each new idea answers the last result.", 16)

# 3 adaptation
A = J("adaptation.json")
s = new("Chart", "Event: an ADMET or Boltz result with a problem (objective near or wrong, hold broken, hard constraint violated). Strict: the next hypothesis targets one of the problem properties. Loose also counts a change of edit site, a pivot, ruling out an edit class or diagnosing a failure. Gemini has 29 problem results with no later hypothesis, so only 21 events count for it. Strict favours hypotheses that name several properties.")
put(s, 1, "Adaptation by model", 36); put(s, 3, "Share of problem results followed by a hypothesis aimed at them", 14, True)
bars(s, [SHORT[a["model"]] for a in A], [("Strict", [a["strict"] for a in A]), ("Loose", [a["loose"] for a in A])], [BLUE, GOLD], "", 1.0, errs={0: [CI["adaptation"]["strict"][a["model"]] for a in A], 1: [CI["adaptation"]["loose"][a["model"]] for a in A]}, side=[("head", "How it is measured"), ("formula", "adaptation = responsive results ÷ problem results"), ("body", "A problem result is an ADMET or Boltz call where an objective is unmet, a hold drifts or a hard constraint breaks."), ("body", "Strict: the next hypothesis targets a property that had a problem. Loose also counts changing the edit site, a pivot, ruling out an edit class or diagnosing a failure."), ("body", "Bars: 95% intervals from resampling the 5 trajectories of each model; wide because n is small.")])

# 4 recurrence: depth-1 subtree scripts, whole graph versus chemistry only
R = J("recurrence_wl.json")
LB, LG = RGBColor(0x99, 0xAD, 0xCC), RGBColor(0xE3, 0xC8, 0x99)
s = new("Chart", "A script is a depth-1 WL subtree: a node together with its direct neighbours, with edge types and labels, found in at least 3 of a model's 5 tasks across at least two targets. Recurrence is the share of a trajectory's nodes whose subtree is a script. Baseline: labels shuffled among nodes of the same kind within each trajectory, edges kept, 100 permutations. Whole graph: 42 to 55% of nodes against a baseline of 24 to 38%, excess +0.10 to +0.19, all seven models above the 95th percentile. Chemistry only (decisions with error recovery removed, hypotheses, edits and measurements of non-errored calls, measurements attached to their decisions so no node is isolated): 11 to 19% against 1 to 14%, excess +0.05 to +0.12, all seven above. Deeper subtrees (depth 2 and 3) hardly repeat, 0 to 15% of nodes, and the shuffle baseline is weak there, so they are not reported.")
put(s, 1, "Script recurrence", 36); put(s, 3, "Share of nodes in a depth-1 script seen in 3 or more tasks (k = 3)", 14, True)
bars(s, [SHORT[r["model"]] for r in R], [("Whole graph", [r["whole_obs"] for r in R]), ("Whole graph, baseline", [r["whole_base"] for r in R]), ("Chemistry only", [r["chem_obs"] for r in R]), ("Chemistry only, baseline", [r["chem_base"] for r in R])], [BLUE, LB, GOLD, LG], "", 1.0, "0.00", True, label_idx={0, 2}, errs={0: [(c["est"], c["lo"], c["hi"]) for c in [CI["recurrence"]["whole"][r["model"]] for r in R]], 1: [(c["base"], c["base"], c["p95"]) for c in [CI["recurrence"]["whole"][r["model"]] for r in R]], 2: [(c["est"], c["lo"], c["hi"]) for c in [CI["recurrence"]["chem"][r["model"]] for r in R]], 3: [(c["base"], c["base"], c["p95"]) for c in [CI["recurrence"]["chem"][r["model"]] for r in R]]}, side=[("head", "How it is measured"), ("formula", "recurrence = nodes in a script ÷ all nodes"), ("body", "A script is a subtree (a node and its direct neighbours, with edge types) found in at least k = 3 tasks across at least 2 targets."), ("body", "Baseline: labels shuffled among nodes of the same kind within each trajectory."), ("body", "Whole graph: every node and edge, errors included. Chemistry only: decisions, hypotheses, edits and measurements; errored calls dropped."), ("body", "Bars on observed values: 95% intervals from resampling the 5 trajectories, with scripts fixed. Bars on baselines: the 95th percentile of the shuffles.")])

# 5 call-out
s = new("Call-Out", "Scripts are depth-1 subtrees found in at least 3 tasks. Whole graph: 42 to 55% of nodes in a script against a shuffled baseline of 24 to 38%. Chemistry only: 11 to 19% against 1 to 14%. All seven models are above the baseline's 95th percentile in both. The whole graph repeats far more than the chemistry-only graph because the tool routine repeats.")
put(s, 1, "What the numbers say", 36)
put(s, 2, "7 of 7", 32); put(s, 3, "models are above the shuffled baseline, on the whole graph and on chemistry only (depth-1 subtrees, k = 3).", 18)
put(s, 4, "42–55%", 32); put(s, 5, "of whole-graph nodes sit in a script, against 11 to 19% of chemistry-only nodes. The tool routine repeats more than the chemistry.", 18)
put(s, 6, "+0.05–0.19", 20); put(s, 7, "recurrence above the shuffled baseline: +0.10 to +0.19 on the whole graph, +0.05 to +0.12 on chemistry only.", 18)

# 6 fingerprinting
F = J("fingerprint.json")
s = new("Bulleted List", "For each trajectory: build its Weisfeiler-Lehman subtrees (depth 3, coarse labels), compare with every trajectory on a different task by Jaccard overlap, take the nearest one and check whether it is the same model. Chance is 4 same-model candidates out of 28, 14%. Same-task trajectories are excluded because other models on the same task look alike for that reason.")
put(s, 1, "How fingerprinting works", 36); clear_unused(s, {1, 2})
put(s, 2, ["Turn each trajectory into the set of subgraphs around its nodes: every step with its neighbours up to three edges away.",
           "Compare it with the 28 trajectories on other tasks by overlap of those sets (subtrees of depth 0 to 3 combined), and take the single most similar.",
           "Count a hit when that nearest trajectory is from the same model. Chance is 14%.",
           "Same-task trajectories are excluded, since other models on the same task look alike."], 16)
s = new("Chart", "Whole graph with error classes: 71% (0.6 to 1.0 per model on coarse labels; 71% on fine labels too). Error classes hidden: 63%. Chemistry only (tool-call and observation nodes removed, measurements re-attached to their decisions so none is isolated): 43% coarse, 37% fine. An earlier chemistry-only figure of 20% left the measurement nodes without edges and was too low. So the chemistry steps carry a good share of the fingerprint, but the whole graph is clearly more recognisable. Depth 3 was the best of the depths tried: accuracy is 34% at depth 0, 60% at depth 2, 71% at depth 3, 66% at depth 4 and 51% at depth 8, so the exact figure is partly tuned. Each model has five trajectories, so each bar is a multiple of 0.2: read the average. The earlier transition-set version gave 54% (all edges) and 37% (chemistry steps only).")
put(s, 1, "Fingerprinting a model", 36); put(s, 3, "Nearest trajectory on another task is the same model, coarse labels", 14, True)
bars(s, [SHORT[t["model"]] for t in F], [("Whole graph", [t["full_coarse"] for t in F]), ("Errors hidden", [t["whole_coarse"] for t in F]), ("Chemistry steps only", [t["chem_coarse"] for t in F]), ("Chance", [t["chance"] for t in F])], [BLUE, GOLD, RGBColor(0x00, 0x66, 0x77), GREY], "", 1.0, "0.0", errs={0: [CI["fingerprint"]["full_coarse"][t["model"]] for t in F], 1: [CI["fingerprint"]["whole_coarse"][t["model"]] for t in F], 2: [CI["fingerprint"]["chem_coarse"][t["model"]] for t in F]}, side=[("head", "How it is measured"), ("formula", "accuracy = hits ÷ trajectories"), ("body", "Hit: the trajectory with the highest Jaccard overlap of WL subtrees (depth 0 to 3 combined), among those on other tasks, is from the same model."), ("body", "Chance = 4 same-model candidates ÷ 28 = 14%."), ("body", "Chemistry only drops tool-call and observation nodes; measurements stay attached to their decisions."), ("body", "Bars: 95% Wilson intervals for k hits out of 5; they span most of the axis.")])

# 8 trajectory vendi
V = J("vendi_trajectories.json"); C = J("vendi_contrast.json")
wl = next(c for c in C if c["kernel"] == "WL" and c["level"] == "coarse")
s = new("Chart", f"The Vendi score is the effective number of distinct items: 1 if a model's five trajectories are identical, 5 if all differ. Built from pairwise similarity between every two trajectories (Weisfeiler-Lehman subgraph kernel, subtrees of depth 0 to 3 combined; the mean score rises from 1.9 at depth 0 to 3.6 at depth 8, with the model order unchanged). Gemini is the most varied, MiniMax and Qwen the least. Seven models on one task score {wl['same_task_across_models']} of 7 (about 42%), against 48 to 68% of the maximum for one model across its five tasks, so the task shapes behaviour more than the model does. The transition-Jaccard version saturates (4.1 to 4.9) and does not separate models.")
put(s, 1, "Trajectory Vendi score", 36); put(s, 3, "Effective number of distinct trajectories among a model's five (1 to 5)", 14, True)
bars(s, [SHORT[v["model"]] for v in V], [("Coarse labels", [v["wl_coarse"] for v in V]), ("Fine labels", [v["wl_fine"] for v in V])], [BLUE, GOLD], "", 5.0, "0.0", side=[("head", "How it is measured"), ("formula", "Vendi = exp( −Σ λᵢ ln λᵢ )"), ("body", "λᵢ are the eigenvalues of K ÷ n, where K holds the pairwise cosine similarity of WL subtree counts (depth 0 to 3 combined) between a model's n = 5 trajectories."), ("body", "1 means all trajectories are identical, 5 means all are different."), ("body", "No interval: with 5 trajectories a resampling interval for this score is biased and not meaningful.")])

# 10 limits
s = new("Bulleted List", "The pilot checks that the pipeline runs and behaves sensibly. It does not validate the metric.")
put(s, 1, "Limits of the pilot", 36); clear_unused(s, {1, 2})
put(s, 2, ["One task per target, so the same-target control and the task-label shuffle cannot run.",
           "Labels come from a model labeller with no human check; edits are unchecked against the 90% accuracy gate.",
           "Five trajectories per model: Vendi of trajectories spans only 1 to 5 and single bars are noisy.",
           "Scripts are depth-1 subtrees; deeper ones barely repeat, and the label-shuffle baseline is weak at depth 2 and above.",
           "Next: label the full corpus (about 85,000 texts) and validate on the same-target control."], 16)

# new intro, dividers, correlation
s = new("Bulleted List", "Memorization: script recurrence and fingerprinting. Exploration: adaptation and subgraph Vendi.")
put(s, 1, "Four metrics, two axes", 36); clear_unused(s, {1})
rows4 = [("Axis", "Metric", "Question it answers", "A high value means"),
         ("Memorization", "Script recurrence", "Do the same subgraphs turn up across different tasks?", "A replayed routine"),
         ("Memorization", "Fingerprinting", "Can a trajectory be matched to its model from its steps alone?", "A recognisable style"),
         ("Exploration", "Adaptation", "After a result shows a problem, does the next hypothesis target it?", "It responds to feedback"),
         ("Exploration", "Subgraph Vendi", "How many distinct trajectories does a model produce?", "Varied runs")]
gt = s.shapes.add_table(len(rows4), 4, Inches(2.62), Inches(2.5), Inches(10.0), Inches(3.6)).table
for i, w in enumerate([1.6, 1.9, 4.4, 2.1]): gt.columns[i].width = Inches(w)
for i, r in enumerate(rows4):
    for j, v in enumerate(r):
        cell(gt.cell(i, j), v, i == 0 or j == 0, BLUE if i == 0 else (RGBColor(0xF2, 0xF2, 0xF2) if i % 2 == 0 else None), RGBColor(255, 255, 255) if i == 0 else INK)

s = new("Call-Out", "Five tasks, seven models, so these are first looks and not validated measures. Recurrence: all seven models above the shuffled baseline on the whole graph and on chemistry steps alone, with depth-1 subtrees. Fingerprinting: the nearest trajectory on another task is the same model 71% of the time on the whole graph and 43% on chemistry steps alone, against 14% chance. Adaptation: 0.49 strict over 365 problem results, per model 0.38 to 0.90. Subgraph Vendi: 2.4 to 3.4 of a possible 5 per model.")
put(s, 1, "First look, five tasks", 36)
put(s, 2, "7 of 7", 32); put(s, 3, "models repeat subgraphs across tasks more than a shuffled baseline predicts, on the whole graph and on chemistry steps alone (script recurrence).", 18)
put(s, 4, "43–71%", 32); put(s, 5, "of trajectories have their closest match on another task in the same model, against 14% chance: 71% on the whole graph, 43% on chemistry steps alone.", 18)
put(s, 6, "0.49", 40); put(s, 7, "of problem results are followed by a hypothesis that targets them (adaptation). Subgraph Vendi runs from 2.4 to 3.4 of 5, Gemini highest.", 18)

s = new("Section Title", "Memorization: script recurrence on subgraphs, then fingerprinting."); put(s, 1, "Memorization", 40)
s = new("Section Title", "Exploration: adaptation, then the Vendi scores."); put(s, 1, "Exploration", 40)

s = new("Bulleted List", "Spearman correlations over 7 models; per trajectory over 35.")
put(s, 1, "Do the axes agree?", 36); clear_unused(s, {1, 2})
put(s, 2, ["Subgraph Vendi should fall as script recurrence rises: trajectories that share subgraphs look alike.",
           "Across 7 models, Vendi against whole-graph recurrence is -0.96 at k = 3 and -0.86 at k = 4: the expected sign, and strong.",
           "Against recurrence above the shuffled baseline it is -0.43 and -0.21; for chemistry-only recurrence the link is weak (-0.14, -0.39).",
           "Whole-graph recurrence and Vendi now use the same subtree unit, so a strong link is partly built in.",
           "With 7 models, treat all of these as suggestive."], 16)


# SMDD intro and trajectory-graph visual
s = new("Two-Column", "SMDD-Bench lead optimization gives an agent a lead molecule and a stated goal, with tools to predict ADMET properties and binding (Boltz) and to run Python and RDKit. Success is judged on the submitted molecules. The pass rate hides how the agent got there, and a high pass rate is compatible with replaying a fixed routine on every task. The metrics in this deck read the trajectory instead.")
put(s, 2, "The SMDD benchmark", 36); put(s, 3, "The task", None, True); put(s, 4, "The issue", None, True)
put(s, 1, "Given a lead molecule, an agent proposes analogs that improve one property by a stated margin, hold others within tolerance and meet hard constraints such as a Boltz binding probability above 0.7. It works with ADMET predictors, Boltz and Python.", 16)
put(s, 5, "A pass rate says whether the agent succeeded, not how. Did it explore, reading each result and changing course, or replay a routine that works whatever the task? We measure this from the trajectories.", 16)

s = new("Bulleted List", "One real trajectory: Gemini 3.1 Pro on the CYP1B1 clearance task, 11 tool calls. Each call becomes a decision (what the agent says it is doing), an action (the tool call) and an observation (what came back). Measurements of properties hang off the observation and are scored against the task prompt. Hypotheses, edits and feedback edges are read from the reasoning text. Green arcs show the next hypothesis targeting the property that had a problem.")
put(s, 1, "A trajectory is a graph", 36); clear_unused(s, {1, 3})
put(s, 3, "One Gemini 3.1 Pro run on a CYP1B1 task. Each call is a decision, action and observation; measurements, hypotheses, edits and feedback attach to them.", 11)
s.shapes.add_picture(D + "trajectory_graph.png", Inches(2.55), Inches(2.3), width=Inches(10.0))

order = [0, 14, 15, 1, 9, 10, 11, 3, 4, 5, 6, 12, 2, 7, 13, 8]
lst = prs.slides._sldIdLst; items = list(lst)
for el in items: lst.remove(el)
for i in order: lst.append(items[i])
prs.save(OUT); print("saved", OUT, len(prs.slides._sldIdLst), "slides")
