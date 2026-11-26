"""Pipeline stage: music. ACE-Step candidates for the score, from the public Hugging Face Space.

A candidate is only regenerated when its inputs change. Every call adds a line to runs.jsonl.
Pick the score by setting score.chosen in storyboard.json to one of the seeds.
"""

import shutil
import sys
import time
from datetime import datetime, timezone

from narration import RUNS_PATH, digest, log_run
from images import env_value
from validate import ROOT, load_storyboard

MUSIC_DIR = ROOT / "outputs" / "music"


def request_for(score, seed):
    return {"model": score["model"], "selected_model": "acestep-v15-xl-turbo", "generation_mode": "custom", "simple_query_input": "", "simple_vocal_language": "unknown",
            "param_4": score["prompt"], "param_5": "[Instrumental]", "param_10": score["steps"],
            "param_11": score["guidance_scale"], "param_12": False, "param_13": str(seed),
            "param_15": score["duration_s"], "param_16": 1, "param_30": "mp3", "param_32": False,
            "param_14": None, "param_17": None, "param_18": "", "param_47": None}


def find_audio(result):
    """First audio file anywhere in the Space's response."""
    if isinstance(result, str):
        return result if result.endswith((".mp3", ".wav", ".flac")) else None
    if isinstance(result, dict):
        result = list(result.values())
    if isinstance(result, (list, tuple)):
        return next((found for found in map(find_audio, result) if found), None)
    return None


def candidate(seed, folder=MUSIC_DIR):
    """Path of a saved candidate, or None."""
    found = sorted(p for p in folder.glob(f"candidate_{seed}.*") if p.suffix != ".sha256")
    return found[0] if found else None


def is_current(score, seed, folder=MUSIC_DIR):
    key = folder / f"candidate_{seed}.sha256"
    return (candidate(seed, folder) is not None and key.is_file()
            and key.read_text() == digest(request_for(score, seed)))


def main() -> None:
    score = load_storyboard()["score"]
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    todo = [s for s in score["seeds"] if not is_current(score, s)]
    for seed in sorted(set(score["seeds"]) - set(todo)):
        print(f"candidate {seed}: cached")
    if not todo:
        return
    if not env_value("HF_TOKEN"):
        print("music: no HF_TOKEN in .env, so no ACE-Step call was made (the anonymous GPU quota is too small).")
        if score["chosen"] is None:
            print("music: the edit uses the synthesized fallback score")
            return
        sys.exit("music: the chosen candidate must be regenerated; add HF_TOKEN")
    from gradio_client import Client
    client = None
    for seed in todo:
        request = request_for(score, seed)
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stage": "music",
                 "model": score["model"], "seed": seed, "request_sha256": digest(request)}
        start = time.monotonic()
        try:
            client = client or Client(score["model"], verbose=False, token=env_value("HF_TOKEN") or None)
            args = {k: v for k, v in request.items() if k != "model"}
            result = client.submit(api_name="/generation_wrapper", **args).result(timeout=420)
            source = find_audio(result)
            if source is None:
                raise ValueError(f"no audio in the response: {str(result)[:300]}")
            suffix = "." + source.rsplit(".", 1)[-1]
            shutil.copy(source, MUSIC_DIR / f"candidate_{seed}{suffix}")
            (MUSIC_DIR / f"candidate_{seed}.sha256").write_text(entry["request_sha256"])
        except Exception as exc:
            log_run(RUNS_PATH, {**entry, "status": "error", "latency_s": round(time.monotonic() - start, 2),
                                "error": f"{type(exc).__name__}: {exc}"[:500]})
            message = f"Music stopped: {type(exc).__name__}: {exc}"
            if score["chosen"] is None:  # the edit then uses the synthesized fallback score
                print(message)
                return
            sys.exit(message)
        log_run(RUNS_PATH, {**entry, "status": "ok", "latency_s": round(time.monotonic() - start, 2)})
        print(f"candidate {seed}: wrote")


if __name__ == "__main__":
    main()
