"""Guard the exact boundaries of the optional single-invitation retry aid."""

import unittest

from town import reply39
from town.v48d import answer_rows, single_invitation_retries


class InvitationRetries(unittest.TestCase):
    def test_rows_only_for_single_numbered_retries(self):
        obs = {"日": 38, "本人": "居民#43", "编号选择44": True}
        single = [{"编号": 29, "类型": "见面"}]
        multiple = single + [{"编号": 11, "类型": "交友"}]
        original = reply39.prompt
        with single_invitation_retries():
            for page, attempt in ((single, 1), (multiple, 1), (multiple, 2)):
                self.assertEqual(reply39.prompt(obs, page, attempt), original(obs, page, attempt))
            retry = reply39.prompt(obs, single, 2)[1]["content"]
            self.assertEqual(len(answer_rows(obs, single)), 3)
            for label, answer in answer_rows(obs, single):
                self.assertIn(answer, retry)
                self.assertEqual(reply39.parse(single, answer, obs=obs), {29: label})
            self.assertEqual(reply39.parse(single, "{}", obs=obs), {29: "暂缓"})
            with self.assertRaises(ValueError):
                reply39.parse(single, '{"1":2,"29":2}', obs=obs)
        self.assertIs(reply39.prompt, original)
