# Sunken pirate treasure chest - run notes (track_d / fable_max)

## Timing

| | `date +%s` |
|---|---|
| start | 1796668752 |
| end | 1796673855 |
| duration | 5103 s (about 85 min) |

## Iterations (program runs)

- **14 runs of `python3 chest.py`** (build iterations). None of them raised an error. Every build
  was looked at through the shared render script (14 preview renders); run 14 was a code tidy-up
  that left the output byte-identical.
- **10 extra debug invocations** of the same program with `--out` (copies written to a scratch
  folder, never into this folder): 3 back views (`--yaw 180`), 3 closed-lid poses (`--lid 0`),
  4 determinism checks under different `PYTHONHASHSEED` values. 6 of those copies were rendered with
  the shared script as well.
- Total: 24 executions of the program, 20 viewer renders.

## Final asset (from preview/stats.json)

- **Triangles: 36,890** (budget ~40k), vertices 28,686, file 1,937.2 KB (of which 821 KB are the
  7 embedded 256x256 PNG textures), 13 materials, 23 primitives.
- Objects: `ChestBody`, `Lid`, `LidHasp`, `Padlock`, `Sand`, `SpilledCoins`, `Treasure`,
  `TreasureChest` (7 mesh objects + the root).
- `bbox_size_m` [1.331, 1.367, 1.339], `bbox_min_z` 0.0, `has_lid` true.

Node tree, with triangles per node:

```
TreasureChest                root, no mesh, identity
|- Sand             1,764
|- SpilledCoins     1,100
|- ChestBody        9,574
|  `- Padlock         854    pivot = where the shackle hangs on the staple
|- Lid              6,506    translation (0, 0.576, -0.344) = hinge axis,
|  |                         rotation quaternion (-0.3827, 0, 0, 0.9239) = 45 deg open, identity = closed
|  `- LidHasp         402    pivot = hasp hinge pin
`- Treasure        16,690    coins, goblets, pearls, gems
```

Deterministic: SHA-1 of chest.glb is `cd6c64d2d0588c6323803a4475cc859ecb03f1bd` on every run,
also with different `PYTHONHASHSEED` values.

## What was checked

- chest.py re-parses the file it wrote: GLB header and chunk lengths, 4-byte alignment, bufferView
  and accessor bounds, exact float32 POSITION min/max, unit normals, index range, PNG signatures.
- A second, independent checker (scratch folder) found no degenerate triangles and no unused
  accessors, bufferViews, materials or textures; all node quaternions are unit length.
- Not checked: the official Khronos glTF Validator was not run (not installed, and nothing may be
  installed). Only Blender 5.2 was used as a viewer; no real-time engine was tried.
- Back, far side and closed-lid pose were looked at through `--yaw 180` / `--lid 0` copies. With the
  Lid rotation set to identity the lid sits on the body and the hasp lies on the lock plate with
  the staple through its slot.

## Decisions worth knowing

- The lid is at 45 degrees as the brief says; the reference front and three-quarter views show it
  less open, so those two renders differ from the pictures in that respect.
- `LidHasp` is rigid with the lid (identity rotation) so that animating only the `Lid` rotation
  closes the chest correctly. It does not hang by gravity.
- No alpha blending anywhere: moss is opaque geometry plus baked vertex-colour stains.
- `Gold` is double sided because the coins in the pile have no undersides.
- Metalness is kept moderate (0.45 to 0.65) so the metals do not go dark in a viewer without an
  environment map; colours were tuned against the uniform grey world of the shared render script.

## What I would improve

- **Closed pose**: the pearl strand draped over the front rim is pinched in the lid gap when the lid
  is fully closed (its top pearls cut slightly into the lid's lower band), and the coins lying on
  the rim sit inside the lid shell, out of sight. A second pose, or tucking them in during the
  animation, would fix that.
- **Surface painting**: wood, iron and brass use small tiling procedural textures plus vertex-colour
  occlusion. A per-part unwrapped atlas with baked AO, edge wear, knots, end grain and hand-placed
  moss would get closer to the painted look of the reference, and would cut the 13 materials
  (23 draw calls) down to two or three.
- **Coins**: 10- to 14-sided discs with a raised rim and flat colour; an embossed face in a normal
  map, more size variety and a real gold response under an environment map would help most.
- **Iron bands**: clean bevelled plates; the reference has a hammered, uneven silhouette.
- **Algae**: soft alpha-blended moss decals and thinner fronds, once the target engine's
  transparency handling is known.
- **Engine check**: add TANGENT attributes and a metallic-roughness map, then test in the real
  fish tank renderer under its own lighting.
- **Sand**: a vertex-colour or alpha fade at the border so the mound blends into the tank floor.
