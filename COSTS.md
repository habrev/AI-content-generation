# Costs

All figures come from `runs.jsonl` as of 26 November 2026, except the build times. Latency is the sum over successful calls and excludes waiting between calls.

| Stage | Calls (ok / failed) | Total latency of ok calls | Median | GPU minutes on our side |
| --- | --- | --- | --- | --- |
| Narration | 24 / 3 | 184 s | 4.6 s | none (hosted API) |
| Reference sheet | 4 / 0 | 50 s | 13.7 s | none (hosted API) |
| Keyframes | 22 / 0 | 234 s | 10.3 s | none (hosted API) |
| Music | 0 / 8 | — | — | none generated |
| Wan 2.2 | not run | — | — | 0 |
| Edit | local CPU, 20 threads | 116 s with all segments new; 45–51 s when one or two changed | — | 0 |

Edit times are from `build_report.json` readings during development, not from `runs.jsonl`.

## List-price equivalent

| Item | Usage | Rate | US$ |
| --- | --- | --- | --- |
| Images | about 2,784 neurons (the code's own upper estimate) | $0.011 per 1,000 neurons | about 0.031 |
| Speech, input | 489 text tokens | $0.50 per 1M | under 0.001 |
| Speech, output | 2,642 audio tokens (105 s of audio) | $9.00 per 1M | about 0.024 |
| **Total** | | | **about 0.055** |

Speech usage covers the calls that logged token counts. Rates were looked up by web search on 26 November 2026 and read from search summaries, so check them before relying on them: [Cloudflare Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [Google Text-to-Speech pricing](https://cloud.google.com/text-to-speech/pricing) (the speech rate is listed through 31 December 2026). The project used free tiers. Claude Code usage for writing the code is not included.
