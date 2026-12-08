# Sunken pirate treasure chest — Sculta run (fable_high)

- Start: 1796669606 (unix) — End: 1796670630 (unix) — wall time ~17 min
- Eval iterations: 21 MCP eval calls total = 6 small capability probes (3 of them syntax errors),
  13 full-model evals via `tools/sculta_mcp_eval.py`, 2 untruncated verification evals (`verify.py`, same MCP call).
- Result (as reported by Sculta): parts=85, all 85 parts WT=ok NM=0 (strict eval OK), F total=41173 polygons.
  GLB: 50,006 triangles, 85 nodes, 81 meshes, 23 materials. Lint: only FLOATING_SHELL / THIN_WALL /
  PART_INTERSECTION warnings on decorative multi-shell parts (rivets, coins, pearls, rust decals) — by design.
- Size: chest ~0.99 m wide (brass caps), 0.65 m deep, body 0.44 m tall, lid open 37 deg on the back hinge;
  sand mound ~1.4 x 1.07 m. Z-up, metres, front = -Y.

## Files
- `gen_chest.py` — Python generator (all geometry parametric) -> `chest.sculta` (206 lines of Sculta-Pipe)
- `chest.glb` — final model (scene=true), `preview.png` — quad render, `preview_iso.png` — iso render
- `build.sh` (regen + eval + export), `verify.py` (full per-part WT/NM check), `glbtris.py` (GLB triangle count)

## Parts (85)
- Sand: sand, sand_lumps, pebbles, sand_coins, sand_coins_tilted
- Body: body_core, body_planks_a/b, body_planks_side_a/b, body_rim, body_band_bottom, body_corner_straps,
  body_caps_top, body_caps_bottom, body_straps, body_rivets, handle_rings, handle_brackets, hinge_knuckles, hinge_leaves
- Lock: lock_plate, lock_ring, lock_staple, padlock_body, padlock_shackle, padlock_keyhole
- Lid (all `lid_*`, modelled closed then rotated about the hinge): lid_frame, lid_band, lid_shell, lid_planks_a/b,
  lid_ends, lid_end_planks_a/b, lid_band_wrap, lid_band_arch, lid_straps, lid_strap_plates, lid_caps, lid_hinge_leaves,
  lid_hasp_plate, lid_hasp_knuckle, lid_hasp_tongue, lid_rivets, lid_barnacles, lid_seaweed, lid_seaweed_end, lid_moss, lid_rust
- Treasure: treasure_bed, treasure_mound, coins_0..10 (≈170 coins grouped by tilt, aligned to the heap slope),
  gem_ruby_big/left/right, gem_emerald_front/back, gem_sapphire_left/right, goblet_left/right (+ _band, _gems_a, _gems_b), pearls (51)
- Sea life / wear: barnacles, seaweed_front, slime_front, slime_side, moss, rust

Heaviest parts (tris): pearls 9056, body_rivets 3992, lid_rivets 2900, coins ~14k total, handle_rings 1152.

## What I'd improve
- No textures: wood grain, hammered/rusty iron mottling and soft moss gradients are only approximated by
  flat materials plus thin rust/moss decal solids.
- Reference is hand-sculpted and wobbly; mine is clean CAD (straight planks/bands, uniform bevels). A lattice/noise
  deform per plank and band would get closer.
- Gems are simple revolved brilliant/step cuts (no real facet layout, opaque material instead of transmission).
- Coins are grouped into 11 tilt classes (batch primitives can only share one rotation), so the pile is a bit regular;
  goblets lack bezels around the studs; pearls have no string.
- Sand is a lofted blob with a flat top plus a few dome lumps — no ripples/grain; lid seaweed/moss decals are
  prism-intersect-shell patches with hard edges.
- Sculta's quad preview is orthographic, so the front view shows less of the lid top than the perspective reference.
