# Sunken pirate treasure chest — opus_high run

- Start: 1796666284 (unix)
- End: 1796667161 (unix)
- Duration: 877 s
- Iterations: 5 full runs of `chest.py` (plus 3 small helper scripts: one top-down debug render of the treasure and two that re-import the GLB to check it)

## Result
- `chest.py`: one deterministic script (seeded `random` and numpy RNGs). It builds the scene from a factory-empty file, exports `chest.glb`, then renders `preview.png` (Cycles, 1024², shadow catcher, composited over light grey).
- Final triangle count is **38,772**. I got this by re-importing `chest.glb` into Blender and counting triangles.

| Object | Tris | Notes |
|---|---|---|
| SunkenTreasureChest | – | empty root at the origin (bottom centre of the sand mound, z=0) |
| Sand | 1,790 | irregular mound, about 1.8 × 1.4 m |
| SpilledCoins | 880 | 8 loose coins plus a 3-coin stack on the sand |
| ChestBody | 7,998 | plank walls, iron rim/bands/corner bands, brass straps/corner caps, rivets, padlock plate and staple, side ring handles, back hinges, barnacles, algae |
| Padlock | 420 | hangs from the staple |
| Lid | 6,878 | origin on the hinge axis (0, 0.32, 0.554 in Blender Z-up), rotated -45° about X; dome planks, end caps, iron bands, brass straps, corner brackets, hasp, barnacles, algae |
| Treasure | 20,806 | coin heap, about 150 coins, 2 jewelled goblets, 8 faceted gems (red/green/blue), 3 pearl strands |

- Chest body is 1.0 m wide (1.12 m including the hardware). Overall height with the lid open is 1.18 m.
- Materials are all Principled BSDF: base colour, metallic and roughness, plus a little emission and coat on the gems and pearls. The wood, iron, brass and sand textures are generated procedurally in numpy, saved as PNGs (also in `tex/`) and packed into the GLB as base-colour images. UVs are box-projected by script. There are no modifiers; everything is real geometry.

## What I would improve
- Normal maps (wood grain, hammered iron, sand ripples) baked from high-poly detail. The wood planks currently read a bit smooth and clean next to the reference.
- More organic algae: the fronds are flat extruded cut-outs. Curved, slightly thick strands, plus vertex-colour moss blending into the wood, would look closer to the reference.
- Coin heap: the coins are still in a fairly even jittered grid. Physics-dropping them, or using instanced coins (glTF `EXT_mesh_gpu_instancing`), would give a more natural pile and cut triangles.
- Gems: a proper brilliant cut with more facets and transmission or IOR, for the sparkle in the reference.
- Wear: rust streaks and edge highlights on the metal, rounded and chipped plank edges, sand pebbles, and a slightly sagging pearl drape.
- LODs and a shared texture atlas (one material per object) to reduce draw calls in the app.
