# Sunken pirate treasure chest - run notes (fable_max)

Files: `chest.py` (single script), `chest.glb` (asset), `preview.png` (1024x1024 render), this file.
Run: `/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P chest.py` (Blender 5.2.0 LTS, about 30 s incl. render).

## Timing
- start: 1796666285 (`date +%s`)
- end: 1796672072
- duration: 5787 s (about 96 min)

## Iterations (script runs)
9 runs of `chest.py`: 7 revisions that changed the output plus 2 confirmation runs with the plain command
(the last three runs wrote a byte-identical `chest.glb`, md5 3cc86786796eae90a134abbbfa19b38e, so the build is deterministic).

1. First full build. Textures did not reach the GLB (images made with `images.new` have no file data) - pink render.
2. Own PNG encoder + in-memory packed images - 6 textures embedded, first valid preview.
3. Colours calibrated against the reference, chunkier padlock/staple/hasp/rivets, thicker sand mound, new camera and lighting.
4. Single-sided clean-up found by a back-face ray-cast check: capped algae ribbons, plank tops, lid inner end faces,
   strap ends, barnacle skirts, jewel bezels; right goblet moved clear of the lid's swing.
5. Full-width hinge pin on the pivot axis (closes the see-through slot between lid and body at every lid angle).
6. Rounder six-plate barnacles, bigger cluster on the lid.
7. Asset re-centred on the sand mound's footprint; nothing reaches below the ground plane.
8. and 9. No-op code tidy-ups, final runs with the exact command above.

Extra checks outside the count: 9 headless builds from throw-away scripts that import `chest.py` (back-face checks from
about 20 camera positions) and one round trip (re-import `chest.glb` with bpy, render it, turn the lid to 0, -20 and -80 deg).

## Final asset
Computed with bpy from the built scene and again by re-importing the exported `chest.glb` (both agree).

**Triangles: 30,856 total** (budget ~40k). 8 mesh objects, flat hierarchy:

| Object | Triangles | Materials | Origin (Blender, m) |
|---|---:|---|---|
| ChestBody | 6,726 | Wood, Iron, Brass, Algae, Barnacle | 0, 0, 0 |
| Lid | 4,800 | Wood, Iron, Brass, Algae, Barnacle | 0.009, 0.391, 0.685 (on the hinge axis) |
| Padlock | 368 | Iron, Dark | 0.009, -0.335, 0.588 (where it hangs on the staple) |
| Handle_L | 320 | Iron | -0.513, 0.039, 0.535 (ring pivot) |
| Handle_R | 320 | Iron | 0.531, 0.039, 0.535 (ring pivot) |
| Treasure | 15,854 | CoinPile, Gold, Gems, Pearl | 0, 0, 0 |
| Sand | 1,208 | Sand, Barnacle (pebbles) | 0, 0, 0 |
| SpilledCoins | 1,260 | Gold | 0, 0, 0 |

- 11 materials (Principled BSDF: base-colour texture or flat colour + metallic/roughness factors; Gems also emissive 0.22),
  all single-sided, no glTF extensions. 21 primitives (draw calls).
- 6 PNG textures generated in the script with numpy and packed into the GLB: tex_wood 512, tex_iron 256, tex_brass 256,
  tex_sand 256, tex_coinpile 256, tex_palette 64 (gradient rows for gold, gems, algae, barnacles). File size 1.82 MB.
- Bounds (Blender, Z up): x -0.797..0.797, y -0.723..0.615, z 0..1.337 with the lid at 45 deg.
  Wooden body 1.00 x 0.66 x 0.62 m. Origin = bottom centre of the sand mound's footprint, ground at z = 0; exported +Y up.
- Lid: mesh modelled closed, origin on the hinge axis (parallel to X), exported at rotation X = -45 deg. 0 = closed,
  more negative = wider open (checked to -80). The node carries extras `hinge_axis`, `closed_rotation_x_deg`, `open_rotation_x_deg`.
  Coins, gems and goblets clear the lid over the whole swing (checked at 0/15/30/45 deg).

## What I would improve
- Bake normal / AO / roughness maps (plank grain relief, hammered iron, coin embossing). Now there is only base colour,
  with one metallic and one roughness value per material.
- Put the six textures into one atlas and merge materials to cut the 21 draw calls to 3 or 4.
- The iron bands are clean and straight; the reference has chunkier, dented, uneven edges.
- The pearl strand draped over the front rim is part of the static Treasure mesh, so with the lid fully closed it is
  pinched through the seam (reads as "hanging out", but it is an intersection). It should be its own object or hidden
  on close. A few loose coins also touch the closed lid's inner shell (8 mm, not visible from outside).
- Treasure uses about half of the triangles (62 pearls, 89 modelled coins). An LOD or a normal-mapped coin heap would help
  low-end devices.
- Algae are simple puffy ribbons plus a texture tint. Alpha cards with a gentle sway animation would suit a fish tank better.
- The sand mound is a smooth analytic height field with a hard rim; a sculpted surface, a normal map and a soft blend
  into the tank floor would look more natural.
- The hasp tongue is rigid with the lid and the padlock/handles are only posed, not rigged with limits.
- Proportions follow the three-quarter reference (body height/width 0.62); the front reference is a bit squatter.
