"""Pipeline stage: narration. Generates one Gemini TTS WAV file per shot.

A shot is only regenerated when its text or the voice settings change.
Every model call, including a failed one, adds a line to runs.jsonl.
"""

import base64
import hashlib
import json
import os
import sys
import time
import wave
from datetime import datetime, timezone

from validate import ROOT, load_storyboard

OUT_DIR = ROOT / "outputs" / "narration"
RUNS_PATH = ROOT / "runs.jsonl"
CALL_TIMEOUT_S = 90
SECONDS_BETWEEN_CALLS = 21  # the free tier allows 3 requests per minute


def api_key():
    """Read GEMINI_API_KEY from the environment, else from the .env file."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    env_file = ROOT / ".env"
    if not key and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "GEMINI_API_KEY":
                key = value.strip().strip("\"'")
    return key


def request_for(voice, text):
    return {
        "model": voice["model"],
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": text,
            "annotations": [{"type": "speech_metadata", "style": voice["style"]}]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice["name"]}]},
    }


def digest(request):
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


def log_run(path, entry):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def is_cached(board, shot, out_dir=OUT_DIR):
    key_path = out_dir / f"{shot['id']}.sha256"
    return ((out_dir / f"{shot['id']}.wav").is_file() and key_path.is_file()
            and key_path.read_text() == digest(request_for(board["voice"], shot["narration"]["text"])))


def generate(board, client, out_dir=OUT_DIR, runs_path=RUNS_PATH, min_interval_s=0):
    out_dir.mkdir(parents=True, exist_ok=True)
    last_call = None
    for shot in board["shots"]:
        request = request_for(board["voice"], shot["narration"]["text"])
        key = digest(request)
        wav_path = out_dir / f"{shot['id']}.wav"
        key_path = out_dir / f"{shot['id']}.sha256"
        if wav_path.is_file() and key_path.is_file() and key_path.read_text() == key:
            print(f"{shot['id']}: cached")
            continue
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "stage": "narration", "shot_id": shot["id"], "model": request["model"],
                 "voice": board["voice"]["name"], "request_sha256": key}
        if last_call is not None:
            time.sleep(max(0, last_call + min_interval_s - time.monotonic()))
        start = last_call = time.monotonic()
        try:
            interaction = client.interactions.create(**request, timeout=CALL_TIMEOUT_S)
            tmp = wav_path.with_suffix(".tmp")
            tmp.write_bytes(base64.b64decode(interaction.output_audio.data))
            with wave.open(str(tmp), "rb") as w:  # reject anything that is not a WAV
                seconds = w.getnframes() / w.getframerate()
            if seconds <= 0:
                raise ValueError("the model returned empty audio")
            tmp.replace(wav_path)
            key_path.write_text(key)
        except Exception as exc:
            log_run(runs_path, {**entry, "status": "error",
                                "latency_s": round(time.monotonic() - start, 2),
                                "error": f"{type(exc).__name__}: {exc}"[:500]})
            raise
        usage = getattr(interaction, "usage", None)
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump(mode="json", exclude_none=True)
        log_run(runs_path, {**entry, "status": "ok",
                            "latency_s": round(time.monotonic() - start, 2),
                            "audio_s": round(seconds, 2), "usage": usage})
        print(f"{shot['id']}: {seconds:.1f}s of audio (shot is {shot['duration_s']}s)")


def main() -> None:
    board = load_storyboard()
    if all(is_cached(board, shot) for shot in board["shots"]):
        print(f"narration: all {len(board['shots'])} lines cached, no API call")
        return
    key = api_key()
    if not key:
        sys.exit("No API key. Add GEMINI_API_KEY=your-key to the .env file.")
    try:
        from google import genai
    except ImportError:
        sys.exit("google-genai is not installed. See README.md.")
    # No hidden SDK retries: one attempt per runs.jsonl line, and errors show at once.
    client = genai.Client(api_key=key, http_options={
        "api_version": "v1beta", "timeout": CALL_TIMEOUT_S * 1000,
        "retry_options": {"attempts": 1}})
    try:
        generate(board, client, min_interval_s=SECONDS_BETWEEN_CALLS)
    except Exception as exc:
        sys.exit(f"Narration stopped: {type(exc).__name__}: {exc}\n"
                 "Finished shots are kept; run again to continue.")


if __name__ == "__main__":
    main()
