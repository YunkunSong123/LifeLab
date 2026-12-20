import json
import unittest
from unittest.mock import patch

from town import cognition17, launch28, letters29, policy


class SocialLimitTests(unittest.TestCase):
    def setUp(self):
        amendment = {
            "existing": ["210801/45/11/social", "210801/45/83/social"],
            "recheck": "210801/45/83/social",
        }
        self.enterContext(patch.object(letters29, "amendment", return_value=amendment))

    def test_word_boundary(self):
        choices = {"friend0": "交友", "pass": "放弃"}
        view = cognition17.Presentation(
            [{"content": "120字内"}], {"914": "friend0", "500": "pass"}, 256
        )
        letters29.apply(view, "210801/46/83/social")
        self.assertEqual(view.budget, 1536)
        self.assertIn("300词", view.messages[0]["content"])
        for word in ("朋友 ", "hello "):
            message = word * 300
            raw = json.dumps({"pick": "914", "message": message})
            self.assertEqual(launch28.normalize(view, raw, choices, {}), raw)
            self.assertEqual(
                policy.validate(view.decode(raw), choices, {}, message_words=300),
                ("friend0", message),
            )
            for pick, text in (("914", message + word), ("500", "hello")):
                with self.assertRaises(ValueError):
                    launch28.normalize(
                        view, json.dumps({"pick": pick, "message": text}), choices, {}
                    )

    def test_unchanged_replay(self):
        for key in (
            "210801/44/83/social",
            "210801/45/11/social",
            "210801/45/83/social",
        ):
            view = cognition17.Presentation(
                [{"content": "120字内"}], {"914": "friend0"}, 256
            )
            letters29.apply(view, key)
            self.assertEqual(view.budget, 256)
            self.assertEqual(view.messages[0]["content"], "120字内")
            self.assertEqual(
                view.message_words, 300 if key == "210801/45/83/social" else None
            )
