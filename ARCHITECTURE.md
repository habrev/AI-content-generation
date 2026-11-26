# Architecture

## Stages

| Stage | Script | Model or tool | Output |
| --- | --- | --- | --- |
| Validate | `validate.py` | JSON Schema plus cross-field rules | pass or fail |
| Narration | `narration.py` | Gemini TTS | one WAV per shot |
| Reference sheet | `reference_sheet.py` | FLUX.2 klein 4B (Cloudflare) | 4 views |
| Keyframes | `keyframes.py` | same, conditioned on the sheet | one image per shot and format |
| Moving shots (optional, not run) | `shots.py`, Kaggle notebook | Wan 2.2 TI2V-5B | one clip per shot |
| Music (no successful run) | `music.py` | ACE-Step 1.5, Hugging Face Space | 3 candidates |
| Edit | `assemble.py`, `film.py`, `score.py` | FFmpeg, NumPy, Pillow | two films |

The storyboard was written directly, not by a pipeline stage. `make film` does not call the Wan stage.

## Contract

`storyboard.json` is the shared contract, checked against `schema/storyboard.schema.json`. It holds the shots, durations, prompts, seeds, narration and subtitles, voice, image and video settings, score settings, music cues, ducking and end card. Validation also checks film length (60–90 s), subtitle reading speed, known references and gap-free music cues.

## Caching

Each output has a `.sha256` file holding a hash of its inputs. It is made again only when the hash differs.

| Output | Hashed inputs |
| --- | --- |
| Narration | model, voice, style, text |
| Image | model, prompt, size, seed, reference image contents |
| Wan clip | keyframe contents, prompts, seed, model, video settings |
| Music candidate | model, prompt, duration, steps, guidance, seed |
| Video segment | source contents, camera move, crop, length, size, render version |

The film join, subtitles, ducking, mix and loudness pass are not cached.

## The edit

- Hard cuts at shot boundaries. The fallback score runs at 60 BPM and shots last whole seconds, so each cut lands on a beat. An ACE-Step score would not be beat-aligned: nothing detects its beat.
- Each still gets the shot's `camera` move; `crop_by_ratio` can reframe one format.
- The score drops by `ducking.reduction_db` under each line, with the storyboard's attack and release.
- Loudness: two-pass FFmpeg `loudnorm`, target −16 LUFS, true-peak limit −1.5 dB. The last build measured −16.2 LUFS and −4.3 dBFS in both films.
- English subtitles are burned in, with separate size and margin for each format.
- The end card picks a font by script, so Latin text inside Amharic displays.

## Failure handling

- Narration, image and music calls from the pipeline add a line to `runs.jsonl`, on success or failure. The Kaggle notebook writes its own log, merged on import.
- No automatic retries in narration or images. A failed run stops; finished outputs stay cached.
- Replaced images and Wan clips move to `history/`.
- The edit refuses missing, out-of-date or overlong narration.
- Without `HF_TOKEN`, the music stage makes no call and the edit uses the fallback score.
