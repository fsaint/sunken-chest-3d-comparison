# Twenty ways to raise one sunken treasure chest

One reference image, one 3D game asset, built 20 different ways: Claude Opus 5.5 and Claude Fable 5.2 at low, high and max effort, writing Blender scripts or plain code with no 3D software, the agent-only 3D engine [Sculta](https://github.com/wrong-nebula/sculta) (formerly Forma), and six paid image-to-3D models on Higgsfield.

The chest is a decoration for a kids' fish tank app. The question was simple: which of these would I actually put in the game?

<img src="docs/images/reference.jpg" width="420" alt="Reference image: a half-open sunken pirate chest with gold and jewels">

*The reference image every run started from (`reference/`).*

## What I found

- **The paid models look the best, and they cost real money.** They generate textures, so the surface reacts to light more convincingly, and they finish in minutes. Two of the six I would not use.
- **Blender and Sculta added little.** Claude writing a plain Python script that outputs the model directly was just as good, sometimes better.
- **High effort is the sweet spot.** Max took 3.5 to 5 times as long as high for a small gain. Low was too poor.
- **My pick: Fable 5.2, high effort, plain code.** About 20 minutes and about $0.55 of tokens, with no extra software.

## Results

Time is wall-clock. For the Claude runs, cost is an estimate of what the tokens would cost at API rates. For Higgsfield, it is the credits charged, converted to dollars. The verdict column is my opinion from looking at each model, nothing more scientific than that. Each run name links to its folder.

### Opus 5.5 · Blender script

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/opus_low.jpg" width="220"> | [Opus 5.5 · low](track_a/opus_low) | 1m 36s | 48k | 9 | $0.07 | 14,604 | 0.9 MB | Looks fake; maybe a secondary asset |
| <img src="docs/images/opus_high.jpg" width="220"> | [Opus 5.5 · high](track_a/opus_high) | 15m 05s | 130k | 23 | $0.20 | 38,772 | 2.2 MB | A lot better, some odd hallucinated plants |
| <img src="docs/images/opus_max.jpg" width="220"> | [Opus 5.5 · max](track_a/opus_max) | 56m 51s | 299k | 94 | $0.47 | 36,906 | 1.9 MB | OK for my game, but about an hour |

### Fable 5.2 · Blender script

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/fable_low.jpg" width="220"> | [Fable 5.2 · low](track_a/fable_low) | 4m 52s | 78k | 12 | $0.23 | 27,078 | 0.8 MB | Good shapes, lacking detail |
| <img src="docs/images/fable_high.jpg" width="220"> | [Fable 5.2 · high](track_a/fable_high) | 19m 36s | 180k | 29 | $0.54 | 27,692 | 1.1 MB | Pretty good. I would use this |
| <img src="docs/images/fable_max.jpg" width="220"> | [Fable 5.2 · max](track_a/fable_max) | 96m 46s | 302k | 105 | $0.90 | 30,856 | 1.7 MB | Very good, not worth the extra time |

### Opus 5.5 · plain code, no Blender

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/d_opus_low.jpg" width="220"> | [Opus 5.5 · low](track_d/opus_low) | 2m 25s | 55k | 8 | $0.09 | 34,848 | 1.0 MB | Pretty bad. I wouldn't use it |
| <img src="docs/images/d_opus_high.jpg" width="220"> | [Opus 5.5 · high](track_d/opus_high) | 17m 34s | 176k | 38 | $0.28 | 37,527 | 2.4 MB | OK, some weirdness in the gold |
| <img src="docs/images/d_opus_max.jpg" width="220"> | [Opus 5.5 · max](track_d/opus_max) | 59m 36s | 344k | 70 | $0.54 | 38,884 | 4.3 MB | I like this a lot |

### Fable 5.2 · plain code, no Blender

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/d_fable_low.jpg" width="220"> | [Fable 5.2 · low](track_d/fable_low) | 7m 20s | 95k | 12 | $0.28 | 33,810 | 1.4 MB | Pretty good |
| <img src="docs/images/d_fable_high.jpg" width="220"> | [Fable 5.2 · high](track_d/fable_high) | 20m 13s | 187k | 25 | $0.55 | 32,724 | 1.4 MB | **My pick.** Good quality in about 20 minutes |
| <img src="docs/images/d_fable_max.jpg" width="220"> | [Fable 5.2 · max](track_d/fable_max) | 85m 33s | 151k | 166 | $0.45 | 36,890 | 1.9 MB | Looks pretty good. I would use this |

### Higgsfield · image to 3D

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/tripo_h31_multiview.jpg" width="220"> | [Tripo H3.1 Multiview](track_c/tripo_h31_multiview) | 3m 53s | – | – | $0.77–0.90 (18 cr) | 38,130 | 9.1 MB | Hallucinated; open on both sides |
| <img src="docs/images/tripo_h31_single.jpg" width="220"> | [Tripo H3.1](track_c/tripo_h31_single) | 3m 52s | – | – | $0.77–0.90 (18 cr) | 38,689 | 9.3 MB | I like this a lot; a few odd details at the back |
| <img src="docs/images/hunyuan3d_v3.jpg" width="220"> | [Hunyuan3D v3](track_c/hunyuan3d_v3) | 3m 44s | – | – | $0.82–0.95 (19 cr) | 39,850 | 39.4 MB | Good quality, a bit glossy, huge file |
| <img src="docs/images/meshy_7.jpg" width="220"> | [Meshy 7](track_c/meshy_7) | 2m 14s | – | – | $1.63–1.90 (38 cr) | 30,000 | 12.5 MB | Good. No obvious errors |
| <img src="docs/images/tripo_p2.jpg" width="220"> | [Tripo P2](track_c/tripo_p2) | 1m 43s | – | – | $1.59–1.85 (37 cr) | 4,521 | 7.0 MB | Bad, and expensive |
| <img src="docs/images/hf_image_to_3d.jpg" width="220"> | [Higgsfield Image to 3D](track_c/hf_image_to_3d) | 4m 22s | – | – | $1.29–1.50 (30 cr) | 30,000 | 11.6 MB | Very good. Expensive |

### Sculta engine · no Blender

| | Run | Time | Tokens | Tool calls | ≈ Cost | Triangles | File | Verdict |
|---|---|---|---|---|---|---|---|---|
| <img src="docs/images/sculta_opus_high.jpg" width="220"> | [Opus 5.5 · high · Sculta](track_sculta/opus_high) | 8m 36s | 124k | 31 | $0.19 | 75,936 | 1.7 MB | I don't like it |
| <img src="docs/images/sculta_fable_high.jpg" width="220"> | [Fable 5.2 · high · Sculta](track_sculta/fable_high) | 17m 21s | 198k | 35 | $0.59 | 50,006 | 1.4 MB | A little shiny, no realism |

## What is in this repo

| Path | Contents |
|---|---|
| `PLAN.md` | The original plan for the comparison |
| `reference/` | The reference image, plus the front and side views made from it |
| `track_a/` | Opus 5.5 and Fable 5.2 writing **Blender scripts**: `chest.py`, `chest.glb`, `notes.md` per run, and `usage.json` |
| `track_d/` | The same models writing **plain code with no 3D software**: `chest.py`, `chest.glb`, `notes.md`, previews |
| `track_c/` | The six **Higgsfield image-to-3D** jobs: `chest.glb` and the job settings (`job.json`) |
| `track_sculta/` | The **Sculta** runs: `gen_chest.py`, `chest.sculta`, `chest.glb`, `notes.md` |
| `renders/` | Every model rendered the same way: front, side and three-quarter views, plus `stats.json` |
| `tools/` | The scripts that rendered the models and built the comparison page |
| `site/` | Source of the comparison page (`index.html`, `data.json`). `data.json` holds all the numbers in the tables above |

## Caveats

- One object, one reference image and **one attempt per method**, with no prompt tuning and no skills. A different object could rank differently.
- The generated scripts are published as the models wrote them, so some contain absolute paths from the machine they ran on. Change those before running them.
- `site/index.html` was built for a hosted page and loads its models from that host, so it will not show the models if opened straight from this repo.
- An account identifier in the Higgsfield job files has been replaced with `user_REDACTED`.
- `track_c/hunyuan3d_v3/chest.glb` is about 39 MB.
