"""Pipeline stage: moving shots (Wan 2.2 image-to-video, run on Kaggle).

  bundle   pack the new or changed shots into a zip to upload to Kaggle
  import   check the zip downloaded from Kaggle and add its clips to outputs/shots/

A clip is cached under a hash of everything that goes into it: keyframe, prompts,
seed, model and video settings. A shot is packed again only when that hash changes.
"""

import argparse
import hashlib
import html
import json
import os
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from images import KEYFRAME_DIR, SHEET_DIR, cache_key, find_image
from keyframes import current_views, folder_for, plan
from narration import RUNS_PATH, digest
from validate import ROOT, load_storyboard

SHOT_DIR = ROOT / "outputs" / "shots"
SETTINGS = ("num_frames", "fps", "steps", "guidance_scale", "dtype")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def job_inputs(board, shot, ratio, keyframe):
    """Everything that affects a clip. The Kaggle notebook hashes this same dictionary."""
    video = board["video"]
    return {"model": video["model"], "shot_id": shot["id"], "aspect_ratio": ratio,
            "keyframe_sha256": file_hash(keyframe),
            "prompt": f"{shot['motion_prompt']} {video['prompt_suffix']}".strip(),
            "negative_prompt": video["negative_prompt"], "seed": shot["seed"],
            **video["sizes"][ratio], **{name: video[name] for name in SETTINGS}}


def cached(folder, shot_id, key):
    key_path = folder / f"{shot_id}.sha256"
    return (folder / f"{shot_id}.mp4").is_file() and key_path.is_file() and key_path.read_text() == key


def stale_keyframes(board, ratio, sheet_dir, keyframe_root):
    """Shot ids whose keyframe is missing or no longer matches the storyboard."""
    views = current_views(board, sheet_dir)
    return {shot["id"] for shot, _, _ in plan(board, views, keyframe_root, [ratio], ())}


def jobs_for(board, ratio, keyframe_root=KEYFRAME_DIR, shot_root=SHOT_DIR, only=()):
    """Return (jobs, cached ids, ids without a keyframe), in priority order."""
    by_id = {s["id"]: s for s in board["shots"]}
    unknown = set(only) - set(by_id)
    if unknown:
        raise ValueError(f"unknown shot id(s): {', '.join(sorted(unknown))}")
    jobs, done, missing = [], [], []
    for shot_id in board["video"]["priority"]:
        if only and shot_id not in only:
            continue
        keyframe = find_image(folder_for(keyframe_root, ratio), shot_id)
        if keyframe is None:
            missing.append(shot_id)
            continue
        inputs = job_inputs(board, by_id[shot_id], ratio, keyframe)
        key = digest(inputs)
        if cached(folder_for(shot_root, ratio), shot_id, key):
            done.append(shot_id)
        else:
            jobs.append({"key": key, "inputs": inputs, "keyframe": keyframe})
    return jobs, done, missing


def write_bundle(jobs, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        manifest = []
        for job in jobs:
            name = f"keyframes/{job['inputs']['shot_id']}{job['keyframe'].suffix}"
            zf.write(job["keyframe"], name)
            manifest.append({"key": job["key"], "inputs": job["inputs"], "keyframe": name})
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))


def bundle(board, ratio, only=(), sheet_dir=SHEET_DIR, keyframe_root=KEYFRAME_DIR, shot_root=SHOT_DIR):
    stale = stale_keyframes(board, ratio, sheet_dir, keyframe_root)
    jobs, done, missing = jobs_for(board, ratio, keyframe_root, shot_root, only)
    blocked = sorted(stale & ({j["inputs"]["shot_id"] for j in jobs} | set(missing)))
    if blocked:
        raise ValueError(f"keyframe(s) missing or out of date for {ratio}: {', '.join(blocked)}. "
                         "Run pipeline/keyframes.py first.")
    for shot_id in done:
        print(f"{shot_id}: cached")
    if not jobs:
        print("Nothing to generate: every requested clip is up to date.")
        return None
    path = shot_root / f"kaggle_bundle_{ratio.replace(':', 'x')}.zip"
    write_bundle(jobs, path)
    print(f"{len(jobs)} shot(s) to generate, in this order:")
    for job in jobs:
        print(f"  {job['inputs']['seed']} {job['inputs']['shot_id']}")
    print(f"Upload to Kaggle: {path}")
    return path


def write_review(board, keyframe_root=KEYFRAME_DIR, shot_root=SHOT_DIR):
    parts = ["<!doctype html><meta charset=utf-8><title>Shot review</title>",
             "<style>body{font-family:sans-serif}figure{display:inline-block;vertical-align:top;margin:.5rem}"
             "img,video{height:360px}</style>"]
    shot_root.mkdir(parents=True, exist_ok=True)
    for ratio in board["aspect_ratios"]:
        parts.append(f"<h2>{ratio}</h2>")
        for shot in board["shots"]:
            clip = folder_for(shot_root, ratio) / f"{shot['id']}.mp4"
            if not clip.is_file():
                continue
            keyframe = find_image(folder_for(keyframe_root, ratio), shot["id"])
            still = ""
            if keyframe:
                still = f'<img src="{html.escape(Path(os.path.relpath(keyframe, shot_root)).as_posix())}">'
            src = html.escape(clip.relative_to(shot_root).as_posix())
            parts.append(f'<figure>{still}<video src="{src}" controls loop></video>'
                         f'<figcaption>{shot["id"]} (seed {shot["seed"]}): '
                         f'{html.escape(shot["motion_prompt"])}</figcaption></figure>')
    (shot_root / "review.html").write_text("\n".join(parts), encoding="utf-8")


def archive_clip(folder, shot_id):
    old = folder / f"{shot_id}.mp4"
    if old.is_file():
        history = folder / "history"
        history.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        old.replace(history / f"{shot_id}.{stamp}.mp4")


def import_results(board, zip_path, keyframe_root=KEYFRAME_DIR, shot_root=SHOT_DIR, runs_path=RUNS_PATH):
    """Add clips whose hash matches the current storyboard, and merge the Kaggle run log."""
    by_id = {s["id"]: s for s in board["shots"]}
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        if "runs_kaggle.jsonl" in names:
            old = set(runs_path.read_text(encoding="utf-8").splitlines()) if runs_path.is_file() else set()
            new = []
            for line in zf.read("runs_kaggle.jsonl").decode("utf-8").splitlines():
                if line.strip() and line not in old:
                    json.loads(line)  # reject a damaged log
                    new.append(line)
            with open(runs_path, "a", encoding="utf-8") as f:
                f.writelines(line + "\n" for line in new)
            print(f"added {len(new)} line(s) to {runs_path.name}")
        results = json.loads(zf.read("results.json")) if "results.json" in names else []
        for result in results:
            shot_id, ratio, key = result["shot_id"], result["aspect_ratio"], result["key"]
            # Only known ids and ratios are used to build paths.
            if shot_id not in by_id or ratio not in board["aspect_ratios"]:
                print(f"skipped unknown clip: {shot_id!r} {ratio!r}")
                continue
            keyframe = find_image(folder_for(keyframe_root, ratio), shot_id)
            if keyframe is None or digest(job_inputs(board, by_id[shot_id], ratio, keyframe)) != key:
                print(f"{shot_id}: skipped, its inputs changed after the bundle was made")
                continue
            folder = folder_for(shot_root, ratio)
            if cached(folder, shot_id, key):
                print(f"{shot_id}: already imported")
                continue
            data = zf.read(f"clips/{shot_id}.mp4")
            if data[4:8] != b"ftyp":
                print(f"{shot_id}: skipped, not an MP4 file")
                continue
            folder.mkdir(parents=True, exist_ok=True)
            archive_clip(folder, shot_id)
            (folder / f"{shot_id}.mp4").write_bytes(data)
            (folder / f"{shot_id}.sha256").write_text(key)
            print(f"{shot_id}: imported")
    write_review(board, keyframe_root, shot_root)


def main() -> None:
    board = load_storyboard()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("bundle", help="zip the shots that need generating")
    pack.add_argument("--aspect", choices=board["aspect_ratios"], default="9:16")
    pack.add_argument("--only", nargs="+", default=[], metavar="SHOT_ID")
    load = commands.add_parser("import", help="import the results zip from Kaggle")
    load.add_argument("zip_path", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "bundle":
            bundle(board, args.aspect, args.only)
        else:
            import_results(board, args.zip_path)
    except Exception as exc:
        sys.exit(f"Shots stage stopped: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
