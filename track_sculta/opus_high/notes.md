# Sunken pirate chest — Sculta run (opus_high)

- Start: 1796670239 · End: 1796670727 (488 s, about 8 min)
- Eval iterations: 11 full-script evals of the chest (1 failed on `//` comment syntax, since Sculta uses `#`). There was also 1 small probe script to check the view and rotation conventions.
- Files: `gen_chest.py` (Python generator, the source of truth), `chest.sculta` (generated), `chest.glb` (scene=true), `preview.png` (quad, 1024).
- Every part reports WT=ok NM=0. Lint only gives the expected floating-shell and part-intersection warnings for the decorative batch parts.
- Size: about 1.0 m wide at the bands (wood body 0.96 x 0.62 x 0.44). The lid is a barrel vault (R = 0.31) hinged at the back top edge and open 34°. The sand mound is 1.43 x 1.18 m.

## Parts (faces as reported by eval)
body_wood 140, body_iron 260, body_brass 268, body_rivets 7488, body_lock 916, body_keyhole 80, body_handles 2464,
lid_wood 484, lid_iron 528, lid_brass 480, lid_rivets 4416, lid_hasp 188, lid_seaweed 724, lid_moss 1584, lid_barnacles 232,
treasure_bed 728, coins (instanced, 300x), gem_ruby 72, gem_emerald 50, gem_sapphire 48, pearls 16208, goblets 2684,
goblet_gems_pink 1056, goblet_gems_green 1056, seaweed 734, moss 1626, barnacles 370, sand 1356, sand_pebbles 480, sand_coins (instanced, 8x).

GLB: 336 mesh nodes, 30 unique meshes, **75,936 scene triangles** (57,464 unique; coins are shared instances).

## What I'd improve
- The wood is flat-coloured. There is no plank grain, no rust or verdigris variation and no worn edges; the reference relies heavily on texture.
- The seaweed is round tubes. The reference has flat leafy fronds and slime drips that follow the surface.
- The lid end panels have no plank grooves, and the lid barrel is a perfect half-cylinder, a little taller than the reference.
- The gems are simple 8-facet brilliants and read small. The big centre ruby and the emerald should be larger and stand more upright.
- The pearls use more triangles than they need (about 16k). Lower sphere segments or instancing would free budget for more coins and a smoother sand mound.
- The sand mound is a coarse loft plus ellipsoid lumps. It needs finer noise and a softer blend into the chest base.
