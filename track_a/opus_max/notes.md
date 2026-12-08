# Sunken pirate treasure chest: run notes (opus_max)

## Timing
- Start: 1796666283 (`date +%s`)
- End: 1796669661
- Duration: 3378 s (about 56 min)

## Iterations
- `chest.py` ran 29 times in total:
  - 13 were full build, export and render passes. I looked at each preview and changed the script after it.
  - 16 were headless `--no-render` runs to find and fix non-deterministic output, so the GLB is now byte-identical on every run.
- I also made 6 diagnostic renders and 4 small inspection scripts in a scratch folder. These re-imported `chest.glb` into an empty scene to check it:
  - open lid, closed lid, front, side and top views
  - materials and textures in the glTF JSON
  - spilled-coin placement
  - bounding box

## Final asset (computed from the exported chest.glb)
- **Total triangles:** 36,906. This is the sum of the index counts over the GLB primitives, and it matches `loop_triangles` in the bpy scene.
- **Hierarchy:** root empty `SunkenTreasureChest` at the origin (the bottom centre of the sand mound, on the ground plane). It has these children:

| Object | Triangles | Notes |
|---|---|---|
| ChestBody | 9,858 | Contents: <br>- planks, iron rim and corner bands, brass straps and corner brackets <br>- rivets, lock plate with staple, back hinges, side ring handles <br>- algae decals and barnacles on the body |
| Lid | 5,562 | Contents: <br>- half-cylinder lid: planks, end caps, iron bands, brass straps and brackets, rivets <br>- hasp (hinge plate, barrel, tongue with keyhole slot), algae and barnacles <br>Origin is on the hinge axis: Blender (0, 0.322, 0.515), glTF translation (0, 0.515, -0.322). Opened -45° about X (quaternion -0.383, 0, 0, 0.924). Set the rotation to 0 to close it; the hasp then drops over the staple. |
| Padlock | 444 | Shackle through the staple; body with keyhole |
| Treasure | 18,362 | Coin heap base, 168 coins, 2 jewelled goblets, 9 faceted gems (red, green, blue), 3 pearl strands |
| Sand | 1,800 | Irregular mound, base at z = 0 |
| SpilledCoins | 880 | 10 coins (one stacked pair) and 4 pebbles on the sand |

- **Size:**
  - Chest body: 1.0 m wide (1.03 m including the bands), 0.62 m deep, 0.47 m tall.
  - Whole asset with the lid open: 1.63 × 1.21 × 1.11 m.
- **Materials:** 19 Principled BSDF materials.
  - Base colour, metallic and roughness factors throughout. Emission on the gems; clearcoat on the pearls.
  - Wood, inner wood, iron, brass and sand use procedural textures painted with numpy: 11 images in total (colour, normal, and an ORM map for iron and brass). They are packed into the GLB as JPEG, and the file is 1.96 MB.
  - No procedural shader nodes are left in the materials. All modifiers (weighted normals) are applied before export.
- **Output files:** `chest.glb`, `preview.png` (Cycles, 1024², three-quarter view, light-grey studio backdrop), and `stats.json` (triangle and node stats written by the script).

## What I would improve next
- **Baked ambient occlusion:** bake an occlusion map on a second, non-overlapping UV set, or into vertex colours. Many real-time engines have no AO, so the inside of the lid and the gaps between coins look flatter there than in the Cycles preview.
- **Unique wood texture:** replace the tiled, box-mapped wood with a per-plank texture atlas. That would allow painted edge wear, darker plank ends, and algae and moss painted into the texture instead of geometry decals; the green drips still look a little like stickers.
- **Fewer draw calls:** merge the 19 materials into about 4 atlas materials and add a LOD (the rivets and pearls are the main triangle cost).
- **Coins:** add a normal map with an embossed face, and more coins standing on edge. I did not put coins on the rim, so the lid can close cleanly.
- **Gems:** use real refraction (KHR_materials_transmission and volume) where the app supports it.
- **Closing the lid:** the pearl strand that drapes over the front rim pushes about 5 pearls through the front band of the closed lid. In the app, either hide that strand or animate it when the lid closes.
- **Lid angle in the preview:** the main reference looks opened less than 45°, so more of the dome is visible there. I kept the requested 45° and raised the preview camera to 22°.
