# Sunken pirate treasure chest - fable_low

- Start: 1796668752, end: 1796669181, duration: 429 s
- Iterations (program runs): 2
- Final triangle count: 33810 (35902 vertices), file ~1.48 MB
- Nodes: TreasureChest (root) > Sand, ChestBody, Lid, Treasure, SpilledCoins
  - Lid: translation (0, 0.562, -0.31) on the hinge axis, rotation -45 deg about X (set rotation to identity to close)
- 19 pbrMetallicRoughness materials; 4 procedurally generated PNG textures embedded (wood, iron/rust, brass, sand)

## What I would improve
- Bevel/round the box edges of planks, bands and brackets for the chunky hand-sculpted look of the reference.
- Wood texture is a simple streak noise; per-plank grain, edge wear and a normal/roughness map would help.
- Gems are simple lathe-faceted shapes with opaque materials; proper cuts and transmission would read better.
- Coins are scattered randomly on a heap surface (some interpenetrate); a stacking pass and embossed faces would be nicer.
- Algae are flat double-sided ribbons; give them thickness / drippy blobs, and add more barnacle variety.
- The hasp tongue is rigid with the lid (correct when closed); it could be a child node so it hangs by gravity when open.
- Not run through the Khronos glTF validator (not available); only verified by Blender import.
