# fable_low - sunken pirate chest

- Start: 1796666284, End: 1796666564, Duration: 280 s
- Iterations (script runs): 3 (run 1 built everything; runs 2-3 only fixed preview lighting/exposure and one goblet tilt)
- Final triangle count: 27,078 (computed with bpy from the scene meshes right before export)
- Objects (tris): Sand 718, ChestBody 7044, Padlock 628, Lid 4880, Treasure 13016, SpilledCoins 792
- Lid: separate object "Lid", origin on the hinge axis (back top edge), exported with -45 deg X rotation (Blender); rotate to 0 to close.
- Materials: flat Principled BSDF colours (base/metallic/roughness, slight emission on gems); no textures.

## What I would improve
- No texture detail: wood grain, rust on iron and algae smears would need a baked texture or vertex colours.
- Coin heap reads a bit like rings (darker inset face); coins interpenetrate randomly, no real stacking.
- Algae is simple flat blades/squashed blobs; barnacles are small. Lid dome algae not curved to the surface.
- Flat-shaded chamfers instead of smooth weighted normals; iron bands are perfectly straight (reference is dented/hammered).
- Rivets and pearls are ~10k tris combined; could be cut with hemispheres/normal maps.
- Hasp on the closed lid would intersect the padlock plate; no collision/closed-pose tuning was checked.
- The exported glb was not re-imported for verification; stats come from the source scene.
