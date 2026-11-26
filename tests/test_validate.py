import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from validate import STORYBOARD_PATH, rule_errors, schema_errors  # noqa: E402

BOARD = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8"))


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.board = copy.deepcopy(BOARD)

    def assert_rejected(self, check, fragment):
        errors = check(self.board)
        self.assertTrue(any(fragment in e for e in errors), errors)

    def test_current_storyboard_is_valid(self):
        self.assertEqual(schema_errors(self.board), [])
        self.assertEqual(rule_errors(self.board), [])

    def test_too_few_shots(self):
        self.board["shots"] = self.board["shots"][:7]
        self.assert_rejected(schema_errors, "$.shots")

    def test_too_many_shots(self):
        self.board["shots"] = (self.board["shots"] * 2)[:13]
        self.assert_rejected(schema_errors, "$.shots")

    def test_missing_motion_prompt(self):
        del self.board["shots"][0]["motion_prompt"]
        self.assert_rejected(schema_errors, "motion_prompt")

    def test_end_card_must_say_ai(self):
        self.board["end_card"]["text_en"] = "The end."
        self.assert_rejected(schema_errors, "text_en")

    def test_film_too_long(self):
        for shot in self.board["shots"]:
            shot["duration_s"] = 12
        self.assert_rejected(rule_errors, "film is")

    def test_unknown_reference(self):
        self.board["shots"][0]["references"] = ["nope"]
        self.assert_rejected(rule_errors, "unknown reference")

    def test_missing_reference_file(self):
        self.board["references"][0]["path"] = "outputs/missing.png"
        self.assert_rejected(rule_errors, "no file")

    def test_duplicate_shot_id(self):
        self.board["shots"][1]["id"] = self.board["shots"][0]["id"]
        self.assert_rejected(rule_errors, "duplicate id")

    def test_music_gap(self):
        self.board["music_cues"][1]["start_s"] += 1
        self.assert_rejected(rule_errors, "expected")

    def test_subtitle_too_fast(self):
        self.board["shots"][0]["narration"]["subtitle_en"] = "word " * 40
        self.assert_rejected(rule_errors, "characters/s")


if __name__ == "__main__":
    unittest.main()
