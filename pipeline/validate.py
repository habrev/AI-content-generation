"""Validate storyboard.json. Every stage loads the storyboard through load_storyboard()."""

import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "storyboard.schema.json"
STORYBOARD_PATH = ROOT / "storyboard.json"

MIN_FILM_S, MAX_FILM_S = 60, 90  # includes the end card
MAX_SUBTITLE_CPS = 17  # subtitle characters per second
MAX_NARRATION_WPS = 2.5  # rough limit; confirm against the generated audio
TOLERANCE_S = 0.001


class StoryboardError(Exception):
    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


def film_duration(board):
    return sum(s["duration_s"] for s in board["shots"]) + board["end_card"]["duration_s"]


def schema_errors(board):
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    found = Draft202012Validator(schema).iter_errors(board)
    return [f"{e.json_path}: {e.message}" for e in sorted(found, key=lambda e: e.json_path)]


def rule_errors(board):
    """Rules JSON Schema cannot express. Assumes the schema check has passed."""
    errors = []
    total = film_duration(board)
    if not MIN_FILM_S <= total <= MAX_FILM_S:
        errors.append(f"film is {total}s; it must be {MIN_FILM_S}-{MAX_FILM_S}s")

    for key in ("references", "shots", "music_cues"):
        ids = [item["id"] for item in board[key]]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            errors.append(f"{key}: duplicate id '{dup}'")

    # A reference view may only build on views listed before it.
    views = []
    for view in board["image"]["reference_views"]:
        if view["id"] in views:
            errors.append(f"reference_views: duplicate id '{view['id']}'")
        for source in view["from"]:
            if source not in views:
                errors.append(f"view '{view['id']}': '{source}' is not an earlier view")
        views.append(view["id"])
    for shot in board["shots"]:
        for view_id in shot["condition_on"]:
            if view_id not in views:
                errors.append(f"{shot['id']}: unknown view '{view_id}'")

    video = board["video"]
    if sorted(video["priority"]) != sorted(s["id"] for s in board["shots"]):
        errors.append("video.priority must list every shot id exactly once")
    if (video["num_frames"] - 1) % 4:
        errors.append("video.num_frames must be 4k+1, for example 81 or 121")
    for ratio, size in video["sizes"].items():
        if size["width"] % 32 or size["height"] % 32:
            errors.append(f"video.sizes {ratio}: width and height must be multiples of 32")

    known = {r["id"] for r in board["references"]}
    for ref in board["references"]:
        if ref["path"] is not None:
            path = (ROOT / ref["path"]).resolve()
            if not path.is_relative_to(ROOT) or not path.is_file():
                errors.append(f"reference '{ref['id']}': no file in the repository at '{ref['path']}'")

    for shot in board["shots"]:
        for ref_id in shot["references"]:
            if ref_id not in known:
                errors.append(f"{shot['id']}: unknown reference '{ref_id}'")
        cps = len(shot["narration"]["subtitle_en"]) / shot["duration_s"]
        if cps > MAX_SUBTITLE_CPS:
            errors.append(f"{shot['id']}: subtitle needs {cps:.1f} characters/s (max {MAX_SUBTITLE_CPS})")
        wps = len(shot["narration"]["text"].split()) / shot["duration_s"]
        if wps > MAX_NARRATION_WPS:
            errors.append(f"{shot['id']}: narration needs {wps:.1f} words/s (max {MAX_NARRATION_WPS})")

    # Music cues must cover the whole film, in order, with no gaps or overlaps.
    expected = 0
    for cue in board["music_cues"]:
        if cue["end_s"] <= cue["start_s"]:
            errors.append(f"{cue['id']}: end_s must be after start_s")
        if abs(cue["start_s"] - expected) > TOLERANCE_S:
            errors.append(f"{cue['id']}: starts at {cue['start_s']}s, expected {expected}s")
        expected = cue["end_s"]
    if abs(expected - total) > TOLERANCE_S:
        errors.append(f"music ends at {expected}s but the film ends at {total}s")
    return errors


def load_storyboard(path=STORYBOARD_PATH):
    try:
        board = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StoryboardError([f"cannot read {path}: {exc}"]) from exc
    errors = schema_errors(board) or rule_errors(board)
    if errors:
        raise StoryboardError(errors)
    return board


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else STORYBOARD_PATH
    try:
        board = load_storyboard(path)
    except StoryboardError as exc:
        sys.exit("INVALID storyboard:\n" + "\n".join(f"  - {e}" for e in exc.errors))
    print(f"VALID: {len(board['shots'])} shots, {film_duration(board)}s including the end card")


if __name__ == "__main__":
    main()
