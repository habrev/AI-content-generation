"""Tests for narration and the radio cut, using fake audio and no network."""

import array
import base64
import io
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import assemble  # noqa: E402
import narration  # noqa: E402
from validate import load_storyboard  # noqa: E402

BOARD = load_storyboard()


def fake_wav(seconds):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(assemble.RATE)
        w.writeframes(array.array("h", [1000] * round(seconds * assemble.RATE)).tobytes())
    return base64.b64encode(buffer.getvalue()).decode()


class FakeClient:
    def __init__(self, seconds=2, fail=False):
        self.calls, self.seconds, self.fail = 0, seconds, fail
        self.interactions = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.calls += 1
        if self.fail:
            raise RuntimeError("quota")
        return SimpleNamespace(output_audio=SimpleNamespace(data=fake_wav(self.seconds)))


class AudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.runs = self.dir / "runs.jsonl"

    def run_lines(self):
        return [json.loads(line) for line in self.runs.read_text().splitlines()]

    def test_logs_each_call_and_uses_cache(self):
        client = FakeClient()
        narration.generate(BOARD, client, self.dir, self.runs)
        narration.generate(BOARD, client, self.dir, self.runs)
        self.assertEqual(client.calls, len(BOARD["shots"]))
        self.assertEqual(len(self.run_lines()), len(BOARD["shots"]))

    def test_failed_call_is_logged(self):
        with self.assertRaises(RuntimeError):
            narration.generate(BOARD, FakeClient(fail=True), self.dir, self.runs)
        self.assertEqual([r["status"] for r in self.run_lines()], ["error"])

    def test_radio_cut_has_film_length(self):
        narration.generate(BOARD, FakeClient(), self.dir, self.runs)
        assemble.build_radio_cut(BOARD, self.dir, self.dir / "cut")
        samples = assemble.read_wav(self.dir / "cut" / "radio_cut.wav")
        self.assertEqual(len(samples), round(assemble.film_duration(BOARD) * assemble.RATE))
        self.assertIn("made with AI", (self.dir / "cut" / "radio_cut.srt").read_text())

    def test_music_is_ducked_under_voice(self):
        curve = assemble.duck_curve(100000, [(30000, [0] * 24000)], BOARD["ducking"])
        self.assertEqual(curve[0], 1.0)
        self.assertAlmostEqual(curve[40000], assemble.gain(-10))
        self.assertEqual(curve[-1], 1.0)

    def test_outdated_narration_is_rejected(self):
        narration.generate(BOARD, FakeClient(), self.dir, self.runs)
        (self.dir / f"{BOARD['shots'][0]['id']}.sha256").write_text("old")
        with self.assertRaisesRegex(ValueError, "out of date"):
            assemble.load_narration(BOARD, self.dir)

    def test_overlong_narration_is_rejected(self):
        narration.generate(BOARD, FakeClient(seconds=9), self.dir, self.runs)
        with self.assertRaisesRegex(ValueError, "needs 9.5s"):
            assemble.load_narration(BOARD, self.dir)


if __name__ == "__main__":
    unittest.main()
