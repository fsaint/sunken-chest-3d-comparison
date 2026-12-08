# Sunken pirate treasure chest: opus_high run

- Start: 1796668751 (`date +%s`)
- End: 1796669778
- Duration: 1027 s (about 17 min)
- Iterations: 8 program runs of `python3 chest.py` (one was a determinism re-run; output md5 matched) and 7 Blender preview renders
- Final triangle count (preview/stats.json): **37,527** triangles, 48,579 vertices, 2.4 MB .glb
- Nodes (stats.json objects): `SunkenTreasureChest` (root), `Sand`, `ChestBody`, `Lid` (child of ChestBody), `Treasure`, `SpilledCoins`
- Materials: 18 (Wood, WoodDark, Iron, Brass, Gold, GoldHeap, Goblet, GobletInner, Ruby, Emerald, Sapphire, Amethyst, Pearl, Sand, Pebble, Algae, Barnacle, Dark)

## How it is built
- `chest.py` uses only the standard library. It builds the meshes from a few generators: bevelled boxes, lathes, tori, arc slabs for the domed lid, convex extrusions, ribbons for seaweed and slime drips, and heightfields for the sand mound and the gold heap. Triangle winding is set automatically from the vertex normals.
- It makes five procedural PNG textures (wood grain with moss and stains, rusty iron, tarnished brass, sand, and a painted coin heap). It encodes them with zlib, CRC and struct, embeds them in the BIN chunk, and maps them with world-space box-projection UVs.
- The GLB is packed by hand: 4-byte aligned bufferViews, float32 POSITION min/max, and uint16 indices. A separate self-check confirmed that the header and chunk lengths, the min/max values, the normal lengths and the index ranges are all valid.
- The lid node's translation is on the hinge axis at (0, 0.545, -0.342). Its rotation is the quaternion [-0.3827, 0, 0, 0.9239], a 45° turn about X. Setting the rotation to identity closes the lid.
- The chest is 1.0 m wide, the front faces +Z, and the origin is at the bottom centre of the sand mound (min Y = 0).

## What I would improve
- The gems still read as soft blobs in EEVEE. They need a proper brilliant cut with more facets, plus transmission/IOR (KHR_materials_transmission/ior) or a baked sparkle texture.
- The wood is lighter and more teal than the reference. I would add per-plank tone variation and baked AO in the corners and under the bands, either as vertex colours or as a small AO texture.
- The seaweed and moss are flat ribbons. Thicker, slightly lifted fronds and a moss decal texture blended on the lower planks would look more organic.
- The gold heap is a textured heightfield with about 80 real coins on top. A second layer of coins at the rim and better contact shadows would sell the "overflowing" look.
- The hasp is rigid in the lid. It could become its own node that dangles. The lid could also get a small inner lip so the closed state seals cleanly.
