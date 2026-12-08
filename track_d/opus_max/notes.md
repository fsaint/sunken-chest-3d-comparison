# Sunken pirate treasure chest (track_d / opus_max)

## Timing
- Start: 1796668751 (`date +%s`)
- End: 1796672294
- Duration: 3543 s (about 59 min)

## Iterations
- 10 runs of `python3 chest.py`: 8 build-and-render iterations, plus 2 re-runs after a dead-code cleanup to confirm the output stayed byte-identical and deterministic (same SHA-1 both times).
- Each build was also checked with a small stdlib GLB checker written for this run (it lives in the session scratchpad, not in this folder). It checks chunk lengths and alignment, bufferView and accessor ranges, exact float32 POSITION min/max, unit normals, index bounds and a unit Lid quaternion. The final build passes with no errors or warnings.

## Final stats (preview/stats.json)
- Triangles: 38,884. Vertices: 47,521 (Blender count). Mesh objects: 5. Materials: 16.
- Objects / nodes: `SunkenTreasureChest` (root, no mesh) > `Sand`, `SpilledCoins`, `ChestBody` > (`Lid`, `Treasure`)
- `Lid`: translation (0, 0.535, -0.344), which lies on the hinge axis at the back top edge. Rotation is a quaternion of -45 degrees about +X (lid open). Identity rotation closes it.
- Materials: Wood, Iron, Brass, Gold, Goblet, GemRed, GemGreen, GemBlue, GemPink, Pearl, Sand, Pebble, Algae, Moss, Barnacle, Dark
- bbox_min_z 0.0: the sand bottom sits on the ground plane, with the origin at the bottom centre. The body is 0.96 m of wood, about 1.03 m with the bands and brackets. The front (padlock) faces +Z.
- The reported bbox height of 1.32 m is an overestimate. The script measures the Lid's local bounding box after rotation; the actual top of the open lid is about 1.17 m.
- File size: 4.4 MB. About 2.5 MB of that is the embedded PNG textures.

## How it is built
- Pure stdlib, one file. The main pieces:
  - A general profile extruder with chamfer rings that shade like rounded edges, mitred ends and ear-clipped caps.
  - Lathe, tube/torus, faceted gem cuts, surface-following decals.
  - A height-map "drop" simulation that stacks about 175 coins.
- Textures are generated procedurally and written as PNG with zlib and adaptive row filters:
  - wood albedo and normal map, with 4 plank variants;
  - rusty iron and tarnished brass, each with albedo, metallic/roughness and normal maps;
  - sand albedo and normal map;
  - coin-face albedo and normal map.
- Vertex colours carry:
  - the darker inside of the chest and lid;
  - fake occlusion on buried coins and around the sand contact;
  - gem facet tints;
  - barnacle craters;
  - seaweed gradients.

## What I would improve
- Gems: use real transmission/IOR (KHR_materials_transmission/ior/volume) or a baked "fake refraction" texture. The current vertex-tint facets read well but are opaque.
- Algae and moss: draw them as alpha-masked texture decals with soft edges. The current raised slabs look a little like stickers up close.
- Texture budget: use one shared atlas, and drop the wood map to 512 px or use KTX2/JPEG-like compression. That would cut the 4.4 MB file to about 1.5 MB.
- Coins: a few more on the heap would close the small gaps. The heap base already uses the coin texture to hide them. Some coins should also lie on edge against the chest walls.
- Slots: make a real slot hole in the hasp and the keyhole. They are dark decals now.
- Closing the lid: the hasp clips the padlock's staple and shackle. Hinging the hasp so it swings when the lid animates would fix that.
