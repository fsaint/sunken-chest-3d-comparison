import json, subprocess, sys
# usage: mcp_eval.py script.sculta out1 [out2 ...]  -> calls sculta-mcp eval(code, out, scene=true)
code = open(sys.argv[1]).read()
outs = sys.argv[2:]
msgs = [
 {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},
 {"jsonrpc":"2.0","method":"notifications/initialized"},
 {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"eval","arguments":{"code":code,"out":outs,"scene":True,"strict":True,"size":int(__import__("os").environ.get("SZ","512")),"view":__import__("os").environ.get("VIEW","quad")}}},
 {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"inspect","arguments":{"lint":True}}},
]
p = subprocess.run(["/Users/fsaint/src/sculta/target/release/sculta-mcp"], input="\n".join(json.dumps(m) for m in msgs)+"\n", capture_output=True, text=True)
for line in p.stdout.splitlines():
    r = json.loads(line)
    if r.get("id") in (2,3):
        res = r.get("result") or r.get("error")
        if isinstance(res, dict) and "content" in res:
            for c in res["content"]:
                if c["type"]=="text": print(c["text"][:6000])
                else: print(f"[{c['type']} content]")
            if res.get("isError"): print("ISERROR")
        else: print(res)
        print("-----")
print(p.stderr[-2000:])
