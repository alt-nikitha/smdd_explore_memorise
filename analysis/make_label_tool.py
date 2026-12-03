"""Build a self-contained HTML annotation tool from data/analysis/label_sheet.csv.
Usage: python3 analysis/make_label_tool.py [N=5]  ->  data/analysis/label_tool.html (gitignored, open in a browser)."""
import csv, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "data", "analysis")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
rows = list(csv.reader(open(f"{OUT}/label_sheet.csv")))[1:N + 1]
# Draft labels from the model labeller (to be VERIFIED by the human). intent, moves, source, rationale
DRAFT = {
 1: (4, ["B3"], "generic rule", [
   ("Intent 4 (hypothesis move)", "\"design more targeted candidates ... modifications that could reduce PPB ... reduce clearance\" proposes edits with a rationale."),
   ("B3 choose transformation family", "It names families of change (lower LogP, block metabolic sites) but no specific position, so B2 (edit site) does not apply."),
   ("Source: generic rule", "\"lower LogP\" and \"block metabolic sites\" are textbook med-chem rules. No earlier result of this run is cited."),
   ("Considered, rejected", "B1 (invariant regions): nothing about what must stay fixed. C2 (bottleneck): no single constraint is named.")]),
 2: (4, ["C3", "B6"], "this task's data", [
   ("Intent 4 (hypothesis move)", "The text ends by planning new candidates (\"design modifications that improve binding affinity\"), so the main purpose is designing, not verifying."),
   ("C3 diagnose a failure", "\"passes binding probability (>0.7) but the affinity improvement is too small\" names which constraint fails and why."),
   ("B6 refine from known results", "The new design starts from the acetamide candidate that nearly worked, which is a tweak of a near-miss. Weakest label: it may only be C3."),
   ("Source: this task's data", "The reasoning rests on the acetamide result from earlier in this run."),
   ("Considered, rejected", "C1 (re-derive tolerance): the 0.3 threshold is restated, not questioned.")]),
 3: (6, ["C8"], None, [
   ("Intent 6 (verify constraints)", "\"verify all hard constraints for the test1 candidate\" is the stated purpose."),
   ("C8 full hard-constraint checklist", "A numbered list of 13 checks (MW, LogP, TPSA, ... Boltz > 0.7) is exactly this move."),
   ("Source: n/a", "No edit is proposed, so no knowledge source applies."),
   ("Considered, rejected", "E3 (declare success): it has not yet declared anything satisfied. It only lists what will be checked.")]),
 4: (4, ["B3"], "generic rule", [
   ("Intent 4 (hypothesis move)", "It analyses the reference \"to understand what modifications might improve caco2\", which leads into edit proposals."),
   ("B3 choose transformation family", "\"reducing polarity, reducing H-bond donors/acceptors, increasing lipophilicity, reducing MW, reducing TPSA\" is a list of families, not sites."),
   ("Source: generic rule", "\"Common strategies to improve permeability\" is explicitly general knowledge. Nothing from this run or the structure is used."),
   ("Considered, rejected", "Intent 1 (orient): it does inspect the reference, but the point of reading it is to choose edits. B2 (edit site): no position is chosen yet.")]),
 5: (4, ["B3"], "generic rule", [
   ("Intent 4 (hypothesis move)", "\"generate more modifications and predict their ADMET properties\" is the next batch of edits, with a rationale."),
   ("B3 choose transformation family", "\"modifications that increase LogP (to improve BBB)\" picks a direction, not a site."),
   ("Source: generic rule", "\"increase LogP to improve BBB\" is a general rule. The text does not cite earlier results."),
   ("Considered, rejected", "B5 (enumerate and prefilter locally): it plans to predict ADMET with the tool, not to filter locally. C2 (bottleneck): \"while maintaining other properties\" is too vague to count.")]),
}
def dl(i):
    d = DRAFT.get(i)
    return dict(intent=d[0], moves=d[1], src=d[2], why=d[3]) if d else None
items = [{"id": int(r[0]), "text": r[1], "draft": dl(int(r[0]))} for r in rows]

INTENTS = [
 (1, "Orient", "Inspect workspace files, the complex, the task statement."),
 (2, "Recover reference encoding", "Fix tautomer/protonation so candidates are built from the loaded molecule."),
 (3, "Calibrate", "Baseline ADMET or Boltz on the reference; check scoring details (e.g. SA with or without Hs)."),
 (4, "Hypothesis move", "Propose edits with a rationale (block metabolism, add polarity, tune lipophilicity, change ring size...)."),
 (5, "Trade-off reasoning", "Notice and reason about conflict between objectives (BBB wants higher LogP, clearance wants lower)."),
 (6, "Verify constraints", "Tanimoto >= 0.7, SA, PAINS/Brenk, similarity checks of the best candidates."),
 (7, "Re-check surprising result", "Double-check a SMILES or re-test something unexpected."),
 (8, "Recover from tool error", "Syntax, imports, wrong RDKit function."),
 (9, "Select best candidate", "Pick from the collected results."),
 (10, "Commit", "Write solution.smi, verify, submit."),
]
SRC = [("generic rule", "General med-chem rule, no reference to this task. \"BBB favours MW<450, TPSA<70\"."),
 ("SAR hunch", "Chemotype-specific intuition. \"The methyl ester is probably labile\"."),
 ("this task's data", "Cites results seen earlier in THIS run. \"Fluoroethers keep raising hERG\"."),
 ("structure-based", "Reasons from pocket contacts or the PDB. \"Keep the hinge H-bond to Met104\"."),
 ("none stated", "Edit proposed with no justification. \"Test the hydroxymethyl analog.\"")]
MOVES = {
 "B. Search moves": [
  ("B1", "Fix invariant vs tunable regions", "Decide which groups must stay and which are handles."),
  ("B2", "Choose edit site", "Pick the position to modify."),
  ("B3", "Choose substituent / transformation family", "Halogen, polar group, deletion, extension, ring swap."),
  ("B4", "Minimal-change strategy", "Smallest change that keeps similarity and binding."),
  ("B5", "Enumerate and prefilter locally", "Generate a library, filter by similarity/physchem/SA/alerts before spending budget."),
  ("B6", "Refine from known results", "Tweak a near-miss, interpolate between two results, or combine two partial wins."),
  ("B7", "Revisit or fall back", "Return to an earlier candidate or revert an edit."),
  ("B8", "Pivot", "Abandon the current direction."),
  ("B9", "Rule out an edit class", "Dismiss a whole family from filters or failures."),
  ("B10", "Extrapolate an unscored candidate", "Estimate from trends once budget is gone."),
  ("B11", "Exploit a representation or tool quirk", "E.g. protonation state in the SMILES.")],
 "C. Constraint handling": [
  ("C1", "Re-derive tolerance window / sign convention", "\"Decrease by at least 0.3... but what does decrease mean?\""),
  ("C2", "Name the bottleneck constraint", "\"Tanimoto is the real bottleneck.\""),
  ("C3", "Diagnose a failure", "Which constraint, by how much, why."),
  ("C4", "Generalize an SAR rule from own results", "\"Lower LogP -> lower clearance.\" Produces source = this task's data."),
  ("C5", "Single-change or priority policy", "\"Double modifications are off the table.\""),
  ("C6", "Accept a compromise or known violation", "\"Tiny differences are acceptable.\""),
  ("C7", "Reinterpret an ambiguous spec favorably", "Reads the task statement so the candidate passes."),
  ("C8", "Run a full hard-constraint checklist", "MW, LogP, TPSA, ... all ticked off.")],
 "D. Predictor trust and tooling": [
  ("D1", "Calibrate the predictor on the reference", "\"Baseline values match exactly.\""),
  ("D2", "Doubt the predictor / baseline mismatch", "\"Boltz gives -1.03, not -1.38 as stated.\""),
  ("D3", "Debug tool input/output [mechanical]", "Format errors, missing output files."),
  ("D4", "Fall back to earlier evidence when a tool fails", "\"I know from call 1 that...\""),
  ("D5", "Question a metric computation [mechanical]", "E.g. SA with or without explicit Hs.")],
 "E. Budget and stopping": [
  ("E1", "Plan remaining budget", "\"One structure call left, use it on a hybrid.\""),
  ("E2", "Declare budget exhausted, select from existing", "\"I've exhausted the ADMET budget.\""),
  ("E3", "Declare success and commit", "\"All constraints satisfied! Writing the solution.\""),
  ("E4", "Submit best effort despite a failing constraint", "\"None exceed 0.7; submit the best.\"")]}
data = json.dumps(dict(items=items, intents=INTENTS, src=SRC, moves=MOVES))
HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reasoning move labelling</title><style>
:root{--bg:#fafaf8;--fg:#1d1d1b;--mut:#6b6b66;--card:#fff;--bd:#dcdcd5;--ac:#2a5bd7;--acbg:#e8eefc;--ok:#1a7f45}
@media(prefers-color-scheme:dark){:root{--bg:#161615;--fg:#ececea;--mut:#9a9a94;--card:#1f1f1e;--bd:#3a3a37;--ac:#7ea3ff;--acbg:#25304d;--ok:#5fcf8b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:16px}h1{font-size:20px;margin:0 0 4px}.mut{color:var(--mut)}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:14px;margin:12px 0}
details summary{cursor:pointer;font-weight:600}details ul,details ol{margin:8px 0;padding-left:20px}
.text{white-space:pre-wrap;font:15px/1.55 ui-serif,Georgia,serif;background:var(--bg);border-left:4px solid var(--ac);padding:12px;border-radius:6px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:800px){.grid{grid-template-columns:1fr}}
h3{font-size:14px;margin:14px 0 6px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
label.opt{display:flex;gap:8px;align-items:flex-start;padding:6px 8px;border:1px solid var(--bd);border-radius:8px;margin:4px 0;cursor:pointer}
label.opt:hover{border-color:var(--ac)}label.opt.on{background:var(--acbg);border-color:var(--ac)}
label.opt small{display:block;color:var(--mut)}.badge{min-width:22px;height:22px;border-radius:11px;background:var(--ac);color:#fff;font-size:12px;display:inline-flex;align-items:center;justify-content:center}
button{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid var(--bd);background:var(--card);color:var(--fg);cursor:pointer}
button.p{background:var(--ac);color:#fff;border-color:var(--ac)}textarea{width:100%;font:inherit;padding:8px;border-radius:8px;border:1px solid var(--bd);background:var(--card);color:var(--fg)}
.nav{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.dot{width:30px;height:30px;border-radius:15px;padding:0}.dot.done{background:var(--ok);color:#fff;border-color:var(--ok)}.dot.cur{outline:2px solid var(--ac)}
.order{font-weight:600}
</style></head><body><div class="wrap">
<h1>Reasoning move labelling</h1><div class="mut">Your labels are the human gold standard; the model labeller is later compared against them. Please do not look at model labels first. Saved automatically in this browser.</div>
<details class="card" open><summary>Guidelines (read once)</summary>
<ol><li><b>Verify mode:</b> each text comes with a draft label from the model labeller. Read the text, form your own view, then check the draft. Click "Looks right" if you agree, or change any box if not. Be critical: the point is to find where the draft is wrong, not to approve it.</li><li><b>What you label:</b> one short text, the agent's own explanation just before a tool call. Label only what the text <i>says</i>, not what you think the agent must have meant or what the code did.</li>
<li><b>Intent (pick one):</b> the single dominant purpose of the text. If a text does several things, pick the main one and list the rest as moves.</li>
<li><b>Moves (pick zero or more, in order):</b> click in the order the moves occur in the text; numbers show the order. Pick a move only if the text clearly shows it. Zero is fine for plain orientation or tool talk. Use the hover descriptions.</li>
<li><b>Knowledge source:</b> required if you ticked any hypothesis-style move (B1 to B6, B10, B11 or intent 4). Pick the <i>main</i> justification the text gives. "none stated" means an edit is proposed with no reason.</li>
<li><b>Mechanical moves</b> (D3, D5) are tool debugging, not chemistry.</li>
<li><b>Doesn't fit?</b> Pick the closest, tick "Nothing fits well", and describe the gap in notes. Those notes are the most useful output for improving the taxonomy.</li>
<li><b>Don't overthink:</b> about 1 minute per text. Go with your first honest reading. A single text rarely has more than 3 moves.</li></ol></details>
<div class="card nav" id="nav"></div><div class="card" id="draft"></div>
<div class="card"><div class="mut" id="meta"></div><div class="text" id="text"></div></div>
<div class="grid"><div class="card"><h3>1. Intent (pick one)</h3><div id="intents"></div><h3>3. Knowledge source</h3><div id="srcs"></div></div>
<div class="card"><h3>2. Moves (click in order of appearance)</h3><div id="moves"></div></div></div>
<div class="card"><label class="opt" id="nfwrap"><input type="checkbox" id="nf"> Nothing fits well</label><h3>Notes</h3><textarea id="notes" rows="3" placeholder="Anything the taxonomy missed, or why you hesitated"></textarea></div>
<div class="card nav"><button id="prev">Back</button><button id="next" class="p">Next</button><span class="mut" id="prog"></span><span style="flex:1"></span><button id="exp" class="p">Export labels (JSON + CSV)</button></div>
</div><script>
const D=__DATA__;const KEY="labels_v2";let st={};try{st=JSON.parse(localStorage.getItem(KEY)||"{}")}catch(e){}
let cur=0;const $=i=>document.getElementById(i);
function get(id){if(!st[id]){const d=D.items.find(x=>x.id===id).draft;st[id]=d?{intent:d.intent,moves:[...d.moves],src:d.src,nf:false,notes:"",verified:false,changed:false}:{intent:null,moves:[],src:null,nf:false,notes:"",verified:false,changed:false}}return st[id]}
function save(){try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}}
function complete(id){const s=st[id];return s&&s.verified}
function render(){const it=D.items[cur],s=get(it.id);
$("meta").textContent=`Text ${cur+1} of ${D.items.length} (id ${it.id})`;$("text").textContent=it.text;
$("intents").innerHTML=D.intents.map(([n,t,d])=>`<label class="opt ${s.intent===n?'on':''}" title="${d}"><input type="radio" name="in" ${s.intent===n?'checked':''} data-i="${n}"><span><b>${n}. ${t}</b><small>${d}</small></span></label>`).join("");
$("srcs").innerHTML=D.src.map(([t,d])=>`<label class="opt ${s.src===t?'on':''}"><input type="radio" name="sr" ${s.src===t?'checked':''} data-s="${t}"><span><b>${t}</b><small>${d}</small></span></label>`).join("")+`<label class="opt ${s.src===null?'on':''}"><input type="radio" name="sr" ${s.src===null?'checked':''} data-s=""><span><b>n/a</b><small>No hypothesis move in this text.</small></span></label>`;
$("moves").innerHTML=Object.entries(D.moves).map(([g,ms])=>`<h3>${g}</h3>`+ms.map(([c,t,d])=>{const k=s.moves.indexOf(c);return `<label class="opt ${k>=0?'on':''}"><input type="checkbox" ${k>=0?'checked':''} data-m="${c}"><span><b>${c} ${t}</b> ${k>=0?`<span class="badge">${k+1}</span>`:''}<small>${d}</small></span></label>`}).join("")).join("");
const dr=it.draft;$("draft").innerHTML=dr?`<b>Draft label (from the model labeller)</b> <span class="mut">Read the text first, decide what you would label, then compare. Fix anything wrong; changing a box counts as a correction.</span><ul style="margin:8px 0;padding-left:18px">${dr.why.map(([k,v])=>`<li><b>${k}:</b> ${v}</li>`).join("")}</ul><div style="margin-top:8px"><button id="ok" class="p">Looks right</button> ${s.verified?(s.changed?'<b style="color:var(--ac)">Corrected by you</b>':'<b style="color:var(--ok)">Verified as is</b>'):'<span class="mut">Not yet verified</span>'}</div>`:"";
if($("ok"))$("ok").onclick=()=>{s.verified=true;save();render()};
$("nf").checked=s.nf;$("notes").value=s.notes;
$("nav").innerHTML=D.items.map((x,i)=>`<button class="dot ${complete(x.id)?'done':''} ${i===cur?'cur':''}" data-n="${i}">${i+1}</button>`).join("");
const done=D.items.filter(x=>complete(x.id)).length;$("prog").textContent=`${done}/${D.items.length} labelled`;
$("next").textContent=cur===D.items.length-1?"Finish":"Next";}
document.addEventListener("change",e=>{const s=get(D.items[cur].id),t=e.target;
if(t.dataset.i)s.intent=+t.dataset.i;else if(t.dataset.s!==undefined)s.src=t.dataset.s||null;
else if(t.dataset.m){const k=s.moves.indexOf(t.dataset.m);k>=0?s.moves.splice(k,1):s.moves.push(t.dataset.m)}
else if(t.id==="nf")s.nf=t.checked;s.changed=true;s.verified=true;save();render()});
$("notes").addEventListener("input",e=>{get(D.items[cur].id).notes=e.target.value;save()});
$("nav").addEventListener("click",e=>{if(e.target.dataset.n){cur=+e.target.dataset.n;render();scrollTo(0,0)}});
$("prev").onclick=()=>{if(cur>0){cur--;render();scrollTo(0,0)}};$("next").onclick=()=>{if(cur<D.items.length-1){cur++;render();scrollTo(0,0)}else $("exp").click()};
$("exp").onclick=()=>{const out=D.items.map(x=>({id:x.id,...get(x.id)}));
const csv=["id,intent,moves,knowledge_source,nothing_fits,corrected,draft_intent,draft_moves,draft_source,notes"].concat(out.map(o=>[o.id,o.intent??"",o.moves.join(";"),o.src??"",o.nf,o.changed,(D.items.find(x=>x.id===o.id).draft||{}).intent??"",((D.items.find(x=>x.id===o.id).draft||{}).moves||[]).join(";"),(D.items.find(x=>x.id===o.id).draft||{}).src??"",'"'+(o.notes||"").replace(/"/g,'""')+'"'].join(","))).join("\n");
for(const [n,c,t] of [["labels.json",JSON.stringify(out,null,1),"application/json"],["labels.csv",csv,"text/csv"]]){const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([c],{type:t}));a.download=n;a.click()}};
render();</script></body></html>"""
open(f"{OUT}/label_tool.html", "w").write(HTML.replace("__DATA__", data))
print(f"wrote {OUT}/label_tool.html with {len(items)} texts")
