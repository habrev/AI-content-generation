# Experiments

These are experiments from the final session on 26 November 2026. Earlier iterations (see `runs.jsonl`; old takes are kept locally, not in Git) were not written up at the time and are not reconstructed here. Image results were judged by looking at the pictures or sampled frames.

## 1. Empty pot in the last shot
- **Hypothesis:** the pot in `s10_first` is full because the shot includes the "batter left in the pot" reference.
- **Change:** removed that reference and described a bare, tilted, empty pot.
- **Result:** the pot is empty in both formats. Two things changed at once, so the cause is not isolated. The new 16:9 image showed children's faces.

## 2. Only the changed shot regenerates
- **Hypothesis:** changing one shot makes calls for that shot only.
- **Change:** the edit in experiment 1, then `make film`.
- **Result:** two image calls, both for `s10_first`; two segments rendered, 16 cached. The log also gained one failed music call (since fixed).

## 3. New seeds to remove faces
- **Hypothesis:** another seed for 16:9 `s09_reach` and `s10_first` will keep children's faces out of frame.
- **Change:** added `seed_by_ratio`; two new image calls.
- **Result:** failed. Both images still showed parts of children's faces.

## 4. Crop instead of regenerating
- **Hypothesis:** a fixed crop removes the faces reliably, with no model call.
- **Change:** added `crop_by_ratio` for both 16:9 shots.
- **Result:** no faces in the sampled frames. In `s09_reach`, the crop also removed the hands and injera.

## 5. Lower crop for s09
- **Hypothesis:** moving the crop down keeps the action and still excludes the faces.
- **Change:** crop top from 0.15 to 0.29.
- **Result:** hands and injera are visible and no child's face in sampled frames. The top of the mother's face is cut off. Only that segment was rendered again. The crop also enlarges the image, so it is softer.

## 6. End card font by script
- **Hypothesis:** "(AI)" shows as boxes because the Ethiopic font has no Latin letters.
- **Change:** choose the font for each run of characters.
- **Result:** "(AI)" displays.

## 7. ACE-Step 1.0, then 1.5
- **Hypothesis:** a public Hugging Face Space can produce three candidates without Kaggle.
- **Change:** called `ACE-Step/ACE-Step`, then `ACE-Step/Ace-Step-v1.5`.
- **Result:** failed. The first returned a server error. The second needed request fields added, then refused for lack of anonymous GPU quota.

## 8. Rebuild without keys
- **Hypothesis:** committed caches are enough to build the film with no model calls.
- **Change:** ran `make film` on a copy without `.venv`, `.env`, film outputs or segments.
- **Result:** both films were built; the log stayed at 61 lines.
