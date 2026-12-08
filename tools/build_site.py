#!/usr/bin/env python3
"""Collect every finished run into site/ for the comparison page.

  python3 tools/build_site.py            # render runs that have no stats yet, then build
  python3 tools/build_site.py --rerender # re-render all runs

For each track_a/<run>/chest.glb: renders with tools/render_glb.py into renders/<run>/,
copies the .glb and renders into site/, and writes site/data.json combining
render stats (triangles, vertices, objects), the agent's notes.md (timing, process)
and track_a/usage.json (tokens, tool calls, wall-clock).
"""
import json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
SITE = ROOT / "site"
ORDER = ["opus_low", "opus_high", "opus_max", "fable_low", "fable_high", "fable_max"]
MODEL_NAME = {"opus": "Opus 5.5", "fable": "Fable 5.2"}
rerender = "--rerender" in sys.argv

usage = json.loads((ROOT / "track_a/usage.json").read_text())
(SITE / "models").mkdir(parents=True, exist_ok=True)
(SITE / "renders").mkdir(parents=True, exist_ok=True)


def notes_info(text):
    """Pull duration and iterations out of the agent's free-form notes.md."""
    info = {}
    m = re.search(r"(?i)duration[^0-9]{0,40}([\d,]+)\s*s", text)
    if m:
        info["duration_s"] = int(m.group(1).replace(",", ""))
    else:
        ts = [int(t) for t in re.findall(r"\b(1[789]\d{8})\b", text)]
        if len(ts) >= 2:
            info["duration_s"] = max(ts) - min(ts)
    m = re.search(r"(?i)(\d+)\s*(?:script runs|iterations|runs)", text) or \
        re.search(r"(?i)iterations?[^0-9]{0,40}(\d+)", text)
    if m:
        info["iterations"] = int(m.group(1))
    return info


runs = []
SCRIPT_TRACKS = [("A", "track_a", ""), ("D", "track_d", "d_")]
for (track, folder, prefix), run in [(t, r) for t in SCRIPT_TRACKS for r in ORDER]:
    rid = prefix + run
    d = ROOT / folder / run
    glb = d / "chest.glb"
    if not glb.exists() or not (d / "notes.md").exists():
        print(f"skip {rid}: not finished yet")
        continue
    rdir = ROOT / "renders" / rid
    if rerender or not (rdir / "stats.json").exists():
        print(f"render {rid} ...")
        subprocess.run([BLENDER, "-b", "--factory-startup", "-P", str(ROOT / "tools/render_glb.py"),
                        "--", str(glb), str(rdir)], check=True, capture_output=True)
    stats = json.loads((rdir / "stats.json").read_text())
    notes = (d / "notes.md").read_text()
    model, effort = run.split("_")
    shutil.copy2(glb, SITE / "models" / f"{rid}.glb")
    for v in ("three_quarter", "front", "side"):
        shutil.copy2(rdir / f"{v}.png", SITE / "renders" / f"{rid}_{v}.png")
    u = usage.get(rid, {})
    runs.append({
        "id": rid, "track": track, "model": MODEL_NAME[model], "effort": effort,
        "glb": f"models/{rid}.glb",
        "triangles": stats["triangles"], "vertices": stats.get("vertices"),
        "objects": stats["objects"], "materials": len(stats["materials"]),
        "has_lid": stats["has_lid"], "file_kb": stats["file_kb"],
        "bbox_m": stats["bbox_size_m"],
        "tokens": u.get("tokens"), "tool_uses": u.get("tool_uses"),
        "wall_s": round(u["duration_ms"] / 1000) if "duration_ms" in u else None,
        **notes_info(notes),
        "notes_md": notes,
    })

# ---- Track C: Higgsfield image-to-3D ----
TRACK_C = [  # id, label, settings, credits (from `higgsfield generate cost`)
    ("tripo_h31_multiview", "Tripo H3.1 Multiview", "3 views, detailed, 40k faces", 18),
    ("tripo_h31_single", "Tripo H3.1", "1 view, detailed, 40k faces", 18),
    ("hunyuan3d_v3", "Hunyuan3D v3", "PBR, 40k faces", 19),
    ("meshy_7", "Meshy 7", "PBR, 30k target", 38),
    ("tripo_p2", "Tripo P2", "detailed texture", 37),
    ("hf_image_to_3d", "Higgsfield Image to 3D", "textured, PBR, 30k target", 30),
]
USD_PER_CREDIT = (0.043, 0.05)
for cid, label, settings, credits in TRACK_C:
    d = ROOT / "track_c" / cid
    glb = d / "chest.glb"
    if not glb.exists():
        print(f"skip {cid}: no chest.glb yet")
        continue
    rdir = ROOT / "renders" / cid
    if rerender or not (rdir / "stats.json").exists():
        print(f"render {cid} ...")
        subprocess.run([BLENDER, "-b", "--factory-startup", "-P", str(ROOT / "tools/render_glb.py"),
                        "--", str(glb), str(rdir)], check=True, capture_output=True)
    stats = json.loads((rdir / "stats.json").read_text())
    web = SITE / "models" / f"{cid}.glb"
    if glb.stat().st_size > 5_000_000:  # web copy: textures capped at 1024 px, JPEG; original untouched
        if not web.exists() or web.stat().st_mtime < glb.stat().st_mtime or web.stat().st_size > 5_000_000:
            print(f"lighten {cid} ...")
            subprocess.run([BLENDER, "-b", "--factory-startup", "-P", str(ROOT / "tools/lighten_glb.py"),
                            "--", str(glb), str(web), "1024"], check=True, capture_output=True)
    else:
        shutil.copy2(glb, web)
    for v in ("three_quarter", "front", "side"):
        shutil.copy2(rdir / f"{v}.png", SITE / "renders" / f"{cid}_{v}.png")
    wall = None
    if (d / "start").exists() and (d / "end").exists():
        wall = int((d / "end").read_text()) - int((d / "start").read_text())
    runs.append({
        "id": cid, "track": "C", "model": "Higgsfield", "effort": label, "label": label,
        "settings": settings, "glb": f"models/{cid}.glb",
        "triangles": stats["triangles"], "vertices": stats.get("vertices"),
        "objects": stats["objects"], "materials": len(stats["materials"]),
        "has_lid": stats["has_lid"], "file_kb": stats["file_kb"], "web_kb": round(web.stat().st_size / 1024, 1),
        "bbox_m": stats["bbox_size_m"], "credits": credits, "usd": [round(credits * u, 2) for u in USD_PER_CREDIT],
        "wall_s": wall,
        "notes_md": f"Higgsfield `{cid}` job from the reference image(s).\nSettings: {settings}.\n"
                    f"Cost: {credits} credits (about ${credits*USD_PER_CREDIT[0]:.2f}-{credits*USD_PER_CREDIT[1]:.2f}).\n"
                    f"Time: generation wall-clock including queue.\nOne generated mesh, so no separate Lid to animate.",
    })

# ---- Sculta engine: runs built with the Sculta modelling engine (track_sculta/) ----
# (id, folder, model, effort, label, default notes)
SCULTA_RUNS = [
    ("sculta_opus_high", ROOT / "track_sculta" / "opus_high", "Opus 5.5", "high", "Opus 5.5 · high · Sculta",
     "Opus 5.5 (high effort) subagent run with the Sculta engine. No Blender involved."),
    ("sculta_fable_high", ROOT / "track_sculta" / "fable_high", "Fable 5.2", "high", "Fable 5.2 · high · Sculta",
     "Fable 5.2 (high effort) subagent run with the Sculta engine. No Blender involved."),
]
for sid, sd, smodel, seffort, slabel, sdefault in SCULTA_RUNS:
    if not (sd / "chest.glb").exists():
        continue
    rdir = ROOT / "renders" / sid
    if rerender or not (rdir / "stats.json").exists():
        print(f"render {sid} ...")
        subprocess.run([BLENDER, "-b", "--factory-startup", "-P", str(ROOT / "tools/render_glb.py"),
                        "--", str(sd / "chest.glb"), str(rdir)], check=True, capture_output=True)
    stats = json.loads((rdir / "stats.json").read_text())
    shutil.copy2(sd / "chest.glb", SITE / "models" / f"{sid}.glb")
    shutil.copy2(rdir / "three_quarter.png", SITE / "renders" / f"{sid}_three_quarter.png")
    notes = (sd / "notes.md").read_text() if (sd / "notes.md").exists() else sdefault
    u = usage.get(sid, {})
    runs.append({
        "id": sid, "track": "S", "model": smodel, "effort": seffort, "label": slabel,
        "glb": f"models/{sid}.glb",
        "triangles": stats["triangles"], "vertices": stats.get("vertices"),
        "objects": stats["objects"], "materials": len(stats["materials"]),
        "has_lid": stats["has_lid"], "file_kb": stats["file_kb"], "bbox_m": stats["bbox_size_m"],
        "tokens": u.get("tokens"), "tool_uses": u.get("tool_uses"),
        "wall_s": round(u["duration_ms"] / 1000) if "duration_ms" in u else None,
        "notes_md": notes,
        **notes_info(notes),
    })

GROUPS = [
    ["Opus 5.5 · Blender script", ["opus_low", "opus_high", "opus_max"]],
    ["Fable 5.2 · Blender script", ["fable_low", "fable_high", "fable_max"]],
    ["Opus 5.5 · plain code, no Blender", ["d_opus_low", "d_opus_high", "d_opus_max"]],
    ["Fable 5.2 · plain code, no Blender", ["d_fable_low", "d_fable_high", "d_fable_max"]],
    ["Higgsfield · image to 3D", [c[0] for c in TRACK_C]],
    ["Sculta engine · no Blender", ["sculta_opus_high", "sculta_fable_high"]],
]
PENDING_LABEL = {r: r.replace("_", " ").title() for g in GROUPS for r in g[1]}
for r in runs:
    if r["track"] in ("A", "D"):
        r["label"] = f"{r['model']} · {r['effort']}"
for cid, label, *_ in TRACK_C:
    PENDING_LABEL[cid] = label
for run in ORDER:
    m, e = run.split("_")
    PENDING_LABEL[run] = f"{MODEL_NAME[m]} · {e}"
    PENDING_LABEL["d_" + run] = f"{MODEL_NAME[m]} · {e} · code"

refs = SITE / "reference"
refs.mkdir(exist_ok=True)
for name in ("ref_02_sunken_pirate", "ref_02_front", "ref_02_side"):
    src = ROOT / "reference" / f"{name}.png"
    dst = refs / f"{name}.jpg"
    if src.exists() and (not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime):
        subprocess.run(["sips", "-Z", "1024", "-s", "format", "jpeg", str(src), "--out", str(dst)],
                       check=True, capture_output=True)

# Published page: .glb files are artifact assets, served at /_blob/<id> (see site/asset_urls.json).
# Runs without an uploaded asset keep their local models/ path and are listed below as needing upload.
asset_urls = json.loads((SITE / "asset_urls.json").read_text()) if (SITE / "asset_urls.json").exists() else {}
for r in runs:
    if r["id"] in asset_urls:
        r["glb"] = asset_urls[r["id"]]
    else:
        print(f"NEEDS UPLOAD: {r['id']} -> site/{r['glb']}")
(SITE / "data.json").write_text(json.dumps({"groups": GROUPS, "pending": PENDING_LABEL, "runs": runs}, indent=1))
print(f"wrote {len(runs)} runs to {SITE/'data.json'}")
for r in runs:
    print(f"  {r['id']:20} tris={r['triangles']:>6} verts={r['vertices']} tokens={r.get('tokens')} credits={r.get('credits')} "
          f"agent_s={r.get('duration_s')} wall_s={r.get('wall_s')} iters={r.get('iterations')}")
