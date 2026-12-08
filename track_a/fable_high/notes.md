# Sunken pirate treasure chest - run notes (fable_high)

## Timing
- Start: 1796666284 (`date +%s`)
- End:   1796667442
- Duration: 1158 s (~19.3 min)
- Script runs (iterations): 6 (5 build/look iterations + 1 repeat run to confirm the export is byte-identical; sha1 of chest.glb matched across the last two runs)

## Result
- `chest.py` - single script, builds from an empty file, seeded (`SEED = 11`), exports `chest.glb` and renders `preview.png` (1024x1024, EEVEE).
- `chest.glb` - 1,205,404 bytes, +Y up, 7 embedded textures (wood colour+normal 512px; iron colour, brass colour, shared metal normal, sand colour+normal 256px), generated with numpy in the script and packed (no procedural nodes).
- Final triangle count: **27,692** (counted in the scene and confirmed by re-importing chest.glb in a fresh Blender).
- Bounding box of the re-imported file (Blender Z-up, metres): x -0.936..0.935, y -0.842..0.693, z 0.000..1.500. Chest body is 1.0 m wide; origin is at the bottom centre of the sand mound.

## Object list (from the re-imported .glb)
| Object | Parent | Triangles | Materials |
|---|---|---|---|
| SunkenChest (empty, root at origin) | - | - | - |
| ChestBody | SunkenChest | 5,546 | Wood, Iron, Brass, Algae, Barnacle, Dark |
| Lid | SunkenChest | 4,264 | Wood, Iron, Brass, Algae, Barnacle, Dark |
| Hasp | Lid | 180 | Iron, Dark |
| Padlock | SunkenChest | 278 | Iron, Dark |
| Treasure | SunkenChest | 15,792 | GoldDark, Gold, Bronze, Pearl, Ruby, Emerald, Sapphire, Pink |
| Sand | SunkenChest | 1,020 | Sand |
| SpilledCoins | SunkenChest | 612 | Gold |

Animation notes:
- `Lid` origin is on the hinge axis (back top edge, Blender (0, 0.366, 0.655)). Rotation about its local X: 0 deg = closed, -45 deg = exported pose (in glTF Y-up space this is still the X axis).
- `Hasp` is a child of `Lid` with its origin on the hasp barrel; it is counter-rotated +45 deg so it hangs straight down. Set its X rotation to 0 when the lid is closed (slot lines up with the staple on the lock plate).
- `Padlock` origin is at the top of its shackle (where it hangs on the staple), so it can be swung.
- All materials are Principled BSDF (base colour / metallic / roughness, small emission on gems), backface culling on (single-sided in glTF). No modifiers are left on any object; bevels are done in bmesh and shading uses custom area-weighted normals.

## What I would improve
- Bake ambient occlusion (and the algae/rust placement) into the textures; right now contact shadows depend entirely on the engine lighting, so the chest looks flatter than the reference.
- The wood grain is a tiling streak texture shared by all planks via 8 UV bands; a unique atlas with hand-placed knots, plank end grain and moss gradients near the sand line would get closer to the painted look of the reference.
- Algae fronds/drips are simple raised ribbons and the barnacles are 8-sided cones; both would benefit from more sculpted shapes and a colour gradient (vertex colours or texture).
- Treasure is 57% of the triangle budget (143 coins at 68 tris, ~60 pearls at 64 tris). An LOD or a baked normal-mapped coin-pile surface with fewer loose coins would cut this a lot for mobile.
- Gold/brass/iron rely on an environment map in the target engine (metallic 0.6-0.9); if the app has no IBL the metallic values should be lowered or a matcap-style bake used.
- Gems are opaque with a little emission; transmission/iridescence extensions or a fake-refraction shader would look richer if the app's renderer supports them.
- The lid dome is 8 flat planks (stylised); the goblets have a 14-segment silhouette; both could take another subdivision if budget allows. A small wedge gap is visible at the hinge ends when the lid is open.
