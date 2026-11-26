# Failures

| # | What broke | What was tried | Outcome |
| --- | --- | --- | --- |
| 1 | A narration call hung for about 10 minutes (25 Nov, logged by hand) | Stopped it. The code now uses a 90 s timeout and one attempt per call | No second hang appears in the log |
| 2 | Gemini TTS rate limits: 429 errors for the per-day and per-minute limits | The log shows later successful calls; the code waits 21 s between calls | All 9 lines are cached. The daily limit still applies |
| 3 | No Kaggle access, so no Wan 2.2 run | Used keyframes with camera moves | **Not fixed.** The film has no generated motion |
| 4 | ACE-Step 1.0 Space: `RepositoryNotFoundError` | Switched to the 1.5 Space | See 5 |
| 5 | ACE-Step 1.5: missing request fields, then ZeroGPU quota exceeded | Added the fields; added `HF_TOKEN` support | **Not fixed.** Fallback score synthesized in code |
| 6 | The music stage made a failing call on every `make film` | Make no call without `HF_TOKEN` | Fixed |
| 7 | Narration stage asked for an API key even with every line cached | Check the cache first | Fixed |
| 8 | "(AI)" showed as empty boxes on the end card; the run itself reported success | Font chosen by script. Found only by looking at frames | Fixed |
| 9 | The pot in the last shot was full | New prompt, batter reference removed | Fixed (experiment 1) |
| 10 | Children's faces in 16:9 `s09` and `s10` | New seeds failed; cropped | Fixed in the film's sampled frames. **The uncropped images are still in `outputs/keyframes/`** |

## Picture faults still in the film

Seen in a review of the keyframes; not fixed:

- `s05`: the ingocha is not clearly alone, apart from a serving tray.
- `s05`, `s06`: the stacked injera look like crumpets.
- `s08`: the ingocha looks like a bowl (9:16), or is held rather than set down (16:9).
- `s09`: the injera looks large and pale-golden like a wheat flatbread, which works against "the smallest".
- `s04` (16:9): the size comparison is unclear.
- The kitchen, with a sink and gas burners, looks different from the "modest" kitchen described, and a clay mitad is often drawn as a metal pan.
