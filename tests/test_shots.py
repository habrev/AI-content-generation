"""Tests for the shots stage cache, using fake files and no GPU."""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import shots  # noqa: E402
from validate import load_storyboard  # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypmp42fake"


class ShotCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.keyframes, self.out = self.base / "keyframes", self.base / "shots"
        self.runs = self.base / "runs.jsonl"
        self.board = load_storyboard()
        folder = self.keyframes / "9x16"
        folder.mkdir(parents=True)
        for shot in self.board["shots"]:
            (folder / f"{shot['id']}.png").write_bytes(shot["id"].encode())

    def jobs(self):
        return shots.jobs_for(self.board, "9:16", self.keyframes, self.out)

    def finish(self, jobs):
        """Pretend Kaggle generated these jobs and import the results."""
        path = self.base / "results.zip"
        with zipfile.ZipFile(path, "w") as zf:
            results = []
            for job in jobs:
                shot_id = job["inputs"]["shot_id"]
                zf.writestr(f"clips/{shot_id}.mp4", MP4)
                results.append({"shot_id": shot_id, "aspect_ratio": "9:16", "key": job["key"]})
            zf.writestr("results.json", json.dumps(results))
            zf.writestr("runs_kaggle.jsonl", json.dumps({"stage": "shots"}) + "\n")
        shots.import_results(self.board, path, self.keyframes, self.out, self.runs)

    def pending(self):
        return [job["inputs"]["shot_id"] for job in self.jobs()[0]]

    def test_jobs_follow_priority(self):
        self.assertEqual(self.pending(), self.board["video"]["priority"])

    def test_only_changed_shots_are_regenerated(self):
        self.finish(self.jobs()[0])
        self.assertEqual(self.pending(), [])
        self.board["shots"][0]["motion_prompt"] = "A different motion."
        (self.keyframes / "9x16" / "s10_first.png").write_bytes(b"new keyframe")
        self.assertEqual(self.pending(), ["s10_first", self.board["shots"][0]["id"]])

    def test_changed_setting_regenerates_everything(self):
        self.finish(self.jobs()[0])
        self.board["video"]["steps"] += 1
        self.assertEqual(len(self.pending()), len(self.board["shots"]))

    def test_outdated_result_is_not_imported(self):
        jobs = self.jobs()[0][:1]
        shot_id = jobs[0]["inputs"]["shot_id"]
        next(s for s in self.board["shots"] if s["id"] == shot_id)["seed"] += 100
        self.finish(jobs)
        self.assertFalse((self.out / "9x16" / f"{shot_id}.mp4").exists())

    def test_importing_twice_does_not_repeat_log_lines(self):
        jobs = self.jobs()[0][:1]
        self.finish(jobs)
        self.finish(jobs)
        self.assertEqual(len(self.runs.read_text().splitlines()), 1)

    def test_bundle_holds_manifest_and_keyframes(self):
        path = self.base / "bundle.zip"
        shots.write_bundle(self.jobs()[0][:2], path)
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            self.assertEqual(len(manifest), 2)
            for job in manifest:
                self.assertIn(job["keyframe"], zf.namelist())
                self.assertEqual(shots.digest(job["inputs"]), job["key"])


if __name__ == "__main__":
    unittest.main()
