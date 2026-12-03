import sys,re,os,collections
sys.path.insert(0,"../prototype/trajectory_graphs")
import importlib.util
spec=importlib.util.spec_from_file_location("pp","../prototype/trajectory_graphs/PROTOTYPE_parse.py");pp=importlib.util.module_from_spec(spec);spec.loader.exec_module(pp)
TR="../data/traces"
c=collections.Counter();ex={}
for run in sorted(os.listdir(TR)):
    if not os.path.isdir(f"{TR}/{run}"):continue
    for t in open(f"{TR}/{run}/tasks.txt").read().split():
        for call in pp.parse(f"{TR}/{run}/transcripts/{t}.md"):
            r=call["result"]
            if call["tool"]!="python":
                if re.match(r"\s*(ERROR|Error)",r):
                    k=(call["tool"],re.sub(r"\d+","N",r.strip().split("\n")[0])[:90]);c[k]+=1;ex[k]=r[:150]
            elif "Traceback" in r:
                last=[l for l in r.strip().split("\n") if l.strip()][-1]
                k=("python",re.sub(r"\d+","N",last)[:90]);c[k]+=1
for k,v in c.most_common(40):print(v,k)
print(len(c))
