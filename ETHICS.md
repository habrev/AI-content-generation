# ETHICS

_Consent record, licences of every model and output, labelling plan._

## Consent record

- **Mother:** an invented character described in `storyboard.json`. No photo or likeness of a real person is used as input. **To confirm:** the description is not modelled on anyone I know. If it is, their consent must be recorded here before any image is generated.
- **Children:** only hands and forearms are requested. The image model still drew faces in 16:9 `s09_reach` and `s10_first`; the film crops them out (checked on sampled frames). The current uncropped, AI-generated images remain in `outputs/keyframes/16x9/`; old takes in `history/` are excluded from Git. **Decide whether to remove them before sharing the repository.**
- **Voice:** Gemini's built-in voice (set in `storyboard.json`). No real person's voice is recorded or cloned.

## Licences (models and outputs)

- **Keyframes:** FLUX.2 klein 4B (Black Forest Labs) on Cloudflare Workers AI. Cloudflare's model page links to https://bfl.ai/legal/terms-of-service. **To check:** read those terms and record what they allow for the model and its outputs.
- **Moving shots:** Wan 2.2 TI2V-5B. Its model card (https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers) states Apache 2.0, claims no rights over generated content, and sets rules on acceptable use.
- **Narration:** Gemini TTS, built-in voice. **To check:** Google's Gemini API terms for generated audio.
- **Music:** synthesized by `pipeline/score.py` in this repository; no model or samples. No ACE-Step output is used.
- **Fonts:** DejaVu Sans and Noto Sans Ethiopic. **To check:** their licence files.
- **Wan 2.2:** not used in the current film.

## Labelling plan

- The film ends with a 5-second card in English and Amharic saying it was made with AI.
- When posting, switch on the platform's AI label.
