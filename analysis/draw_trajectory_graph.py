"""Draw one trajectory graph (schema v2) in lanes, for the deck. Usage: draw_trajectory_graph.py <graphs2.json> <run> <task> <out.png> [max_calls]"""
import json, sys, collections
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

graphs, run, task, out = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3], sys.argv[4]
max_calls = int(sys.argv[5]) if len(sys.argv) > 5 else 99
g = next(x for x in graphs if x["run"] == run and x["task"] == task)
LANES = ["Decision", "Hypothesis", "Edit", "Action", "Observation", "Measurement"]
COL = {"Decision": "#00337F", "Hypothesis": "#6A3D9A", "Edit": "#AA6600", "Action": "#7F7F7F", "Observation": "#006677", "Measurement": "#BB0000"}
calls = sorted({n["call"] for n in g["nodes"]})[:max_calls]
cx = {c: i for i, c in enumerate(calls)}
nodes = [n for n in g["nodes"] if n["call"] in cx]
pos, slot = {}, collections.Counter()
for n in nodes:
    k = (n["call"], n["kind"]); j = slot[k]; slot[k] += 1
    pos[n["id"]] = (cx[n["call"]] + 0.18 * (j % 3 - (min(slot[k], 3) - 1) / 2 if n["kind"] in ("Measurement", "Edit") else 0),
                    LANES.index(n["kind"]) - (0.16 * (j // 3) if n["kind"] == "Measurement" else 0))
fig, ax = plt.subplots(figsize=(11.2, 4.3), dpi=200)
ax.set_xlim(-1.5, len(calls) - 0.4); ax.set_ylim(len(LANES) - 0.4, -0.7)
for i, lane in enumerate(LANES):
    ax.axhspan(i - 0.42, i + 0.42, color=COL[lane], alpha=0.06, lw=0)
    ax.text(-1.45, i, lane, ha="left", va="center", fontsize=9, color=COL[lane], fontweight="bold")
STYLE = {"temporal": ("#B0B0B0", 0.9, "-", 0.0), "informs": ("#B0B0B0", 0.7, "-", 0.0), "returns": ("#B0B0B0", 0.7, "-", 0.0),
         "measures": ("#BB0000", 0.7, "-", 0.0), "has": ("#6A3D9A", 1.0, "-", 0.0), "proposes": ("#AA6600", 1.2, "-", 0.0),
         "evaluated_by": ("#AA6600", 0.8, "--", 0.15)}
for e in g["edges"]:
    if e["s"] not in pos or e["t"] not in pos: continue
    (x1, y1), (x2, y2) = pos[e["s"]], pos[e["t"]]
    if e["type"] == "feedback":
        col = "#2E8B57" if e.get("strict") else ("#D98E04" if e.get("loose") else "#BB0000")
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), connectionstyle="arc3,rad=-0.35", arrowstyle="-|>", mutation_scale=9, lw=1.6, color=col, zorder=3))
        continue
    c, w, ls, rad = STYLE[e["type"]]
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), connectionstyle=f"arc3,rad={rad}", arrowstyle="-|>", mutation_scale=6, lw=w, ls=ls, color=c, zorder=2, alpha=0.9))
for n in nodes:
    x, y = pos[n["id"]]
    col = COL[n["kind"]]
    if n["kind"] == "Observation" and n["error"]: col = "#000000"
    if n["kind"] == "Measurement":
        col = {"met": "#2E8B57", "held": "#2E8B57", "ok": "#2E8B57"}.get(n["status"], "#BB0000")
    ax.scatter([x], [y], s=95 if n["kind"] != "Measurement" else 38, color=col, edgecolor="white", linewidth=0.8, zorder=4)
    if n["kind"] == "Hypothesis":
        ax.text(x, y - 0.36, "+".join(sorted({t["property"] for t in n["targets"]}))[:18] or "-", ha="center", fontsize=6.5, color="#6A3D9A")
    if n["kind"] == "Edit":
        ax.text(x, y + 0.34, n["coarse"].replace("_", " "), ha="center", fontsize=6.5, color="#AA6600")
ax.set_xticks(range(len(calls))); ax.set_xticklabels([str(i + 1) for i in range(len(calls))], fontsize=7)
ax.set_xlabel("tool call, in order", fontsize=8); ax.set_yticks([])
for sp in ax.spines.values(): sp.set_visible(False)
from matplotlib.lines import Line2D
leg = [Line2D([0], [0], color="#2E8B57", lw=1.8, label="feedback: next hypothesis targets the problem"),
       Line2D([0], [0], color="#D98E04", lw=1.8, label="feedback: loose response"),
       Line2D([0], [0], color="#BB0000", lw=1.8, label="feedback: no response"),
       Line2D([0], [0], marker="o", color="w", markerfacecolor="#2E8B57", markersize=6, label="measurement met / held"),
       Line2D([0], [0], marker="o", color="w", markerfacecolor="#BB0000", markersize=6, label="measurement with an issue")]
ax.legend(handles=leg, loc="upper center", bbox_to_anchor=(0.5, 1.13), ncol=5, fontsize=6.8, frameon=False, handlelength=1.6)
fig.tight_layout(); fig.savefig(out, facecolor="white"); print("saved", out, len(nodes), "nodes")
