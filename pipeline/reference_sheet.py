"""Pipeline stage: character and style reference sheet. Run and approve this before keyframes."""

import argparse
import html
import sys

from images import (SHEET_DIR, cache_key, cost_note, find_image, generate_image, is_current,
                    make_client, request_for)
from narration import RUNS_PATH
from validate import load_storyboard


def view_prompt(board, view):
    parts = [view["prompt"]]
    if view["id"] != "setting":
        parts.append(f"The woman: {board['character']['description']}")
    parts.append("Photorealistic, natural skin and fabric textures, no text.")
    return " ".join(parts)


def view_request(board, view, folder):
    """Return the request, or None if a view it depends on has not been generated."""
    sources = [find_image(folder, source) for source in view["from"]]
    if None in sources:
        return None
    return request_for(board, view_prompt(board, view), view, view["seed"], sources)


def write_sheet_page(board, folder):
    parts = ["<!doctype html><meta charset=utf-8><title>Reference sheet</title>",
             "<style>body{font-family:sans-serif}figure{display:inline-block;margin:.5rem}</style>",
             "<h1>Character and style reference sheet</h1>"]
    for view in board["image"]["reference_views"]:
        image = find_image(folder, view["id"])
        if image:
            parts.append(f'<figure><img src="{html.escape(image.name)}"><figcaption>'
                         f'{html.escape(view["id"])} (seed {view["seed"]})</figcaption></figure>')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sheet.html").write_text("\n".join(parts), encoding="utf-8")


def make_sheet(board, client=None, folder=SHEET_DIR, runs_path=RUNS_PATH, dry_run=False):
    views = board["image"]["reference_views"]
    if dry_run:
        pending, estimates = [], []
        for view in views:
            request = view_request(board, view, folder)
            if request and is_current(folder, view["id"], cache_key(request)):
                continue
            pending.append(view["id"])
            # Missing sources only affect the estimate, so count them by number.
            estimates.append(request or {**request_for(board, "", view, view["seed"]),
                                         "references": view["from"]})
        print(cost_note(estimates))
        for name in pending:
            print(f"  would generate {name}")
        return
    try:
        for view in views:
            request = view_request(board, view, folder)
            if request is None:
                raise ValueError(f"view '{view['id']}' is missing a source view")
            if is_current(folder, view["id"], cache_key(request)):
                print(f"{view['id']}: cached")
                continue
            client = client or make_client()
            path = generate_image(client, request, folder, view["id"],
                                  {"stage": "reference_sheet", "view_id": view["id"]}, runs_path)
            print(f"{view['id']}: wrote {path.name}")
    finally:
        write_sheet_page(board, folder)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="show what would be called; no API call")
    args = parser.parse_args()
    try:
        make_sheet(load_storyboard(), dry_run=args.dry_run)
    except Exception as exc:
        sys.exit(f"Reference sheet stopped: {type(exc).__name__}: {exc}\nFinished views are kept.")


if __name__ == "__main__":
    main()
