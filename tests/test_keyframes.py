"""Tests for the image stages, using a fake client and no network."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import images  # noqa: E402
import keyframes  # noqa: E402
import reference_sheet  # noqa: E402
from validate import load_storyboard, rule_errors  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfake"


class FakeClient:
    def __init__(self):
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return PNG + str(len(self.requests)).encode()


class KeyframeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.sheet_dir, self.root, self.runs = base / "reference", base / "keyframes", base / "runs.jsonl"
        self.board = load_storyboard()
        self.views = len(self.board["image"]["reference_views"])
        self.client = FakeClient()

    def sheet(self):
        reference_sheet.make_sheet(self.board, self.client, self.sheet_dir, self.runs)

    def frames(self, **kwargs):
        keyframes.make_keyframes(self.board, self.client, self.sheet_dir, self.root, self.runs, **kwargs)

    def test_keyframes_need_a_sheet(self):
        with self.assertRaises(FileNotFoundError):
            self.frames()

    def test_every_keyframe_is_conditioned_on_the_sheet_and_logged(self):
        self.sheet()
        self.frames()
        calls = self.client.requests[self.views:]
        self.assertEqual(len(calls), len(self.board["shots"]) * 2)
        for call in calls:
            self.assertTrue(1 <= len(call["references"]) <= 4)
            self.assertTrue(all(p.parent == self.sheet_dir for p in call["references"]))
        lines = [json.loads(x) for x in self.runs.read_text().splitlines()]
        self.assertEqual(len(lines), len(self.client.requests))
        self.assertTrue((self.root / "review.html").is_file())

    def test_cache_and_new_seed_redo_only_that_shot(self):
        self.sheet()
        self.frames()
        before = len(self.client.requests)
        self.frames()
        self.assertEqual(len(self.client.requests), before)
        self.board["shots"][0]["seed"] += 100
        self.frames()
        self.assertEqual(len(self.client.requests), before + 2)
        self.assertEqual(len(list((self.root / "9x16" / "history").iterdir())), 1)

    def test_changed_view_makes_the_sheet_out_of_date(self):
        self.sheet()
        self.board["image"]["reference_views"][0]["seed"] += 1
        with self.assertRaisesRegex(FileNotFoundError, "out of date"):
            self.frames()

    def test_dry_run_makes_no_calls(self):
        reference_sheet.make_sheet(self.board, self.client, self.sheet_dir, self.runs, dry_run=True)
        self.assertEqual(self.client.requests, [])
        self.sheet()
        self.frames(dry_run=True)
        self.assertEqual(len(self.client.requests), self.views)

    def test_multipart_names_reference_images_in_order(self):
        self.sheet()
        paths = [self.sheet_dir / "front.png", self.sheet_dir / "setting.png"]
        body, content_type = images.multipart({"prompt": "x", "seed": 1}, paths)
        self.assertIn(b'name="input_image_0"; filename="front.png"', body)
        self.assertIn(b'name="input_image_1"; filename="setting.png"', body)
        self.assertTrue(content_type.startswith("multipart/form-data; boundary="))

    def test_unknown_view_is_rejected(self):
        self.board["shots"][0]["condition_on"] = ["nobody"]
        self.assertTrue(any("unknown view" in e for e in rule_errors(self.board)))


if __name__ == "__main__":
    unittest.main()
