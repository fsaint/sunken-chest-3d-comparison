# Sunken pirate treasure chest - run notes (track_d / fable_high)

- Start timestamp: 1796668752
- End timestamp: 1796669951
- Duration: 1199 s
- Iterations: 5 generate+render iterations of `chest.py` (6 program runs counting one extra run for the byte-identical determinism check); plus 2 scratch renders of JSON-patched copies (back view, lid closed) to check the hidden sides and the lid animation.

## Result (from preview/stats.json)
- Triangles: 32,724 (vertices 30,737), file 1,411 KB, 25 materials, 4 embedded PNG textures (wood 512x512, iron/brass/sand 256x256, all generated in the program).
- Bounding box 1.62 x 1.43 x 1.38 m (Blender axes), min height 0.0 (sits on the ground plane), chest body 1.0 m wide, front faces glTF +Z.
- Nodes:
  - SunkenTreasureChest (root, empty)
    - Sand (mound + pebbles)
    - SpilledCoins
    - ChestBody (planks, iron bands, brass straps/brackets, rivets, lock plate, algae, barnacles)
      - Padlock
      - Handle_L, Handle_R (ring handles, pivot on their mounts)
    - Lid (origin on the hinge axis at the back top edge; rotation = -45 deg about X; identity rotation = closed)
      - Hasp (pivot on its hinge barrel)
    - Treasure (coin heap)
      - Goblets, Gems, Pearls

## How it is built
Pure Python 3 stdlib (math, struct, json, zlib, random with fixed seeds). Small toolkit: chamfered boxes with face-weighted normals, lathe, sweep along frames (lid arch bands/straps), tubes, extruded outlines, faceted gems, surface-following algae decals. Triangle winding is derived from the vertex normals. Wood uses a banded plank texture (8 plank variants, 3 mossy) so every plank is real geometry with its own strip of grain.

## What I would improve
- Wood grain still reads a little streaky/procedural; a hand-tuned atlas with unique UVs (plus AO baked into it or vertex colours) would get closer to the painted look of the reference.
- Normal/roughness maps (dents in the iron, hammered edges, coin embossing) - everything is base colour only; metals rely on factors.
- Coin heap is ~125 separate 84-96 tri coins on an underlay (18k tris for the treasure, over half the budget); a baked heap texture with fewer hero coins would be cheaper, and gems could use transmission/IOR extensions instead of two-tone facets.
- Algae are flat-ish decals; alpha-cut fronds or small 3D tufts, and moss placed by unique UVs instead of tiling mossy bands, would look more organic.
- Sand mound has a hard thin rim; a soft alpha/vertex-colour fade into the tank floor and ripples would sit better in the scene.
- Pearl strand pinches through the rim when the lid is fully closed; the app would need to hide or re-pose it for a closed state.
