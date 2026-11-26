# Ingocha

A 74-second AI-made short film about the *ingocha*, the last and smallest injera of the batch, which a mother saves for her children. Amharic narration, English subtitles, in 9:16 and 16:9.

Output: `outputs/film/ingocha_9x16.mp4` and `outputs/film/ingocha_16x9.mp4`.

## Current limits

- **No Wan 2.2 clips.** No Kaggle access was available. Every shot is a still keyframe with a camera move. The Wan stage (`pipeline/shots.py`, `kaggle/wan_i2v.ipynb`) is written and covered by tests but has not been run on a GPU.
- **No ACE-Step score.** All ACE-Step calls failed (see `FAILURES.md`). The score is synthesized by `pipeline/score.py`. It is not model output.
- **No user tests yet** (see `DESIGN.md`).

## Run

Needs Linux, Python 3.12 (with `venv`), `make`, `fc-match`, and the fonts DejaVu Sans and Noto Sans Ethiopic.

```bash
make film
```

This creates `.venv`, installs `requirements.txt` (FFmpeg comes with `imageio-ffmpeg`), validates the storyboard and runs each stage. With the committed `outputs/`, it makes no model calls and needs no keys. This was checked on a copy of the folder without `.venv`, `.env` or the film outputs. It has not been checked from a Git clone or on another machine.

To regenerate changed content, put these in `.env` (never commit it):

| Key | Used for |
| --- | --- |
| `GEMINI_API_KEY` | narration (changed lines only) |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | reference sheet and keyframes |
| `HF_TOKEN` | optional: ACE-Step candidates |

`make test` runs the tests. `python3 pipeline/assemble.py --radio-cut` makes the audio-only draft.

## Change one shot

Edit that shot in `storyboard.json`, then run `make film`.

- `image_prompt`, `references` or `seed`: two new image calls (one per format) and that shot's two video segments.
- `seed_by_ratio`: one image call, for that format.
- `camera` or `crop_by_ratio`: no model call; only the video segment is rendered again.
- Narration text: one new speech call. Picture segments stay cached; the sound and both films are rebuilt.

The final join, subtitles and sound mix are rebuilt on every run.

## ACE-Step score (optional)

1. Add `HF_TOKEN` to `.env` and run `make music`. It requests three candidates (seeds in `score.seeds`). This has not succeeded yet, so a token may not be enough.
2. Listen to `outputs/music/`, set `score.chosen` to a seed, and write down why in `DESIGN.md`.
3. Run `make film`.

## Wan 2.2 (optional, needs Kaggle)

```bash
python3 pipeline/shots.py bundle --aspect 9:16   # after any keyframe change, make a new bundle
python3 pipeline/shots.py import results.zip
make film                                        # uses a clip wherever a current one exists
```

## What it costs

About US$0.05 at list price for the logged narration and image calls. See `COSTS.md`.
