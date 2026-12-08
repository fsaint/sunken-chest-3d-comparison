# Same MCP call as tools/sculta_mcp_eval.py (eval strict scene=true), but prints the untruncated per-part diff summary.
import json, subprocess, sys, re
code = open(sys.argv[1]).read()
msgs = [
 {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},
 {"jsonrpc":"2.0","method":"notifications/initialized"},
 {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"eval","arguments":{"code":code,"scene":True,"strict":True}}},
]
p = subprocess.run(["/Users/fsaint/src/sculta/target/release/sculta-mcp"], input="\n".join(json.dumps(m) for m in msgs)+"\n", capture_output=True, text=True)
for line in p.stdout.splitlines():
    r = json.loads(line)
    if r.get("id") == 2:
        txt = "\n".join(c["text"] for c in r["result"]["content"] if c["type"]=="text")
        parts = re.findall(r"^- (\S+): V=(\d+) F=(\d+) WT=(\S+) NM=(\d+)", txt, re.M)
        bad = [q for q in parts if q[3]!="ok" or q[4]!="0"]
        print(txt.splitlines()[0]); print("parts listed:", len(parts), "bad:", bad, "F total:", sum(int(q[2]) for q in parts))
        if len(sys.argv)>2:
            for q in parts: print(q[0], "V=%s F=%s"%(q[1],q[2]))
