"""Pipeline stage: keyframes. One image per shot and aspect ratio, conditioned on the reference sheet."""

import argparse
import html
import sys
import time

from images import (KEYFRAME_DIR, SHEET_DIR, cache_key, cost_note, find_image, generate_image,
                    is_current, make_client, request_for)
from narration import RUNS_PATH
from reference_sheet import view_request
from validate import load_storyboard

SECONDS_BETWEEN_CALLS = 3


def folder_for(root, ratio):
    return root / ratio.replace(":", "x")


def current_views(board, sheet_dir):
    """Return {view id: image path}; fail if a view is missing or no longer matches the storyboard."""
    views, problems = {}, []
    for view in board["image"]["reference_views"]:
        request = view_request(board, view, sheet_dir)
        if request is None or not is_current(sheet_dir, view["id"], cache_key(request)):
            problems.append(view["id"])
        else:
            views[view["id"]] = find_image(sheet_dir, view["id"])
    if problems:
        raise FileNotFoundError(f"reference view(s) missing or out of date: {', '.join(problems)}. "
                                "Run pipeline/reference_sheet.py first.")
    return views


def keyframe_prompt(board, shot):
    described = {r["id"]: r["description"] for r in board["references"]}
    ids = shot["condition_on"]
    guide = []
    people = [f"image {n}" for n, view in enumerate(ids) if view != "setting"]
    if people:
        guide.append(f"The mother is exactly the woman shown in {', '.join(people)}: same face, skin tone, "
                     "mole on her left cheek, braids, earrings, rust-red dress and white shawl with a green "
                     f"border. {board['character']['description']}")
    if "setting" in ids:
        guide.append(f"Use image {ids.index('setting')} only for the visual style, kitchen and cookware; "
                     "show only the objects this shot asks for.")
    props = " ".join(described[i] for i in shot["references"])
    return " ".join(["One single film still, not a collage.", shot["image_prompt"], *guide,
                     props, board["style"]["image"], "Photorealistic, no text."])


def plan(board, views, root, ratios, only):
    """Return (shot, ratio, request) for every keyframe that is missing or out of date."""
    todo = []
    for shot in board["shots"]:
        if only and shot["id"] not in only:
            continue
        for ratio in ratios:
            request = request_for(board, keyframe_prompt(board, shot), board["image"]["keyframe_sizes"][ratio],
                                  shot.get("seed_by_ratio", {}).get(ratio, shot["seed"]), [views[v] for v in shot["condition_on"]])
            if not is_current(folder_for(root, ratio), shot["id"], cache_key(request)):
                todo.append((shot, ratio, request))
    return todo


def write_review(board, views, root):
    """A local page that puts the sheet beside every keyframe, to compare the character by eye."""
    def figure(path, caption):
        src = html.escape(path.relative_to(root.parent).as_posix())
        return f'<figure><img src="../{src}"><figcaption>{html.escape(caption)}</figcaption></figure>'

    parts = ["<!doctype html><meta charset=utf-8><title>Keyframe review</title>",
             "<style>body{font-family:sans-serif;margin:1rem}figure{display:inline-block;vertical-align:top;"
             "margin:.5rem}img{height:320px}header{position:sticky;top:0;background:#fff}header img{height:200px}</style>",
             "<header>", *(figure(path, name) for name, path in views.items()), "</header>"]
    for ratio in board["aspect_ratios"]:
        parts.append(f"<h2>{ratio}</h2>")
        for shot in board["shots"]:
            image = find_image(folder_for(root, ratio), shot["id"])
            if image:
                parts.append(figure(image, f"{shot['id']} (seed {shot['seed']})"))
    root.mkdir(parents=True, exist_ok=True)
    (root / "review.html").write_text("\n".join(parts), encoding="utf-8")


def make_keyframes(board, client=None, sheet_dir=SHEET_DIR, root=KEYFRAME_DIR, runs_path=RUNS_PATH,
                   ratios=None, only=(), dry_run=False, min_interval_s=0):
    unknown = set(only) - {s["id"] for s in board["shots"]}
    if unknown:
        raise ValueError(f"unknown shot id(s): {', '.join(sorted(unknown))}")
    views = current_views(board, sheet_dir)
    todo = plan(board, views, root, ratios or board["aspect_ratios"], only)
    print(cost_note([request for _, _, request in todo]))
    if dry_run:
        for shot, ratio, _ in todo:
            print(f"  would generate {shot['id']} {ratio}")
        return
    if todo:
        client = client or make_client()
    try:
        for n, (shot, ratio, request) in enumerate(todo):
            if n:
                time.sleep(min_interval_s)
            path = generate_image(client, request, folder_for(root, ratio), shot["id"],
                                  {"stage": "keyframes", "shot_id": shot["id"], "aspect_ratio": ratio},
                                  runs_path)
            print(f"{shot['id']} {ratio}: wrote {path.name}")
    finally:
        write_review(board, views, root)  # also useful when a run stops partway


def main() -> None:
    board = load_storyboard()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aspect", choices=board["aspect_ratios"], help="only this aspect ratio")
    parser.add_argument("--only", nargs="+", default=[], metavar="SHOT_ID", help="only these shots")
    parser.add_argument("--dry-run", action="store_true", help="show what would be called; no API call")
    args = parser.parse_args()
    try:
        make_keyframes(board, ratios=[args.aspect] if args.aspect else None, only=args.only,
                       dry_run=args.dry_run, min_interval_s=SECONDS_BETWEEN_CALLS)
    except Exception as exc:
        sys.exit(f"Keyframes stopped: {type(exc).__name__}: {exc}\nFinished images are kept.")


if __name__ == "__main__":
    main()
