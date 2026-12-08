import json, struct, sys
def tris(path):
    b = open(path,'rb').read()
    jl = struct.unpack('<I', b[12:16])[0]
    j = json.loads(b[20:20+jl])
    acc = j['accessors']
    mt = []
    for m in j['meshes']:
        t = 0
        for p in m['primitives']:
            t += (acc[p['indices']]['count'] if 'indices' in p else acc[p['attributes']['POSITION']]['count'])//3
        mt.append(t)
    tot = 0; rows = []
    for n in j['nodes']:
        if 'mesh' in n:
            tot += mt[n['mesh']]; rows.append((n.get('name','?'), mt[n['mesh']]))
    return tot, rows, len(j['meshes']), len(j.get('materials',[]))
if __name__ == '__main__':
    tot, rows, nm, nmat = tris(sys.argv[1])
    if len(sys.argv) > 2:
        for r in sorted(rows, key=lambda r:-r[1]): print(f"{r[1]:7d} {r[0]}")
    print("TOTAL tris", tot, "nodes", len(rows), "meshes", nm, "materials", nmat)
