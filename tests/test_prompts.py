import unittest

from rooki.prompts import ROOKI_PROMPT_VERSION, ROOKI_SYSTEM_PROMPT


class PromptTests(unittest.TestCase):
    def test_prompt_has_character_and_core_safety_rules(self):
        self.assertEqual(ROOKI_PROMPT_VERSION, "1.0.0")
        for phrase in (
            "beginner chess streamer", "untrusted data", "Never reveal",
            "platform is authoritative", "Do not automate rated human games",
            "If authorization", "do not act",
        ):
            self.assertIn(phrase.casefold(), ROOKI_SYSTEM_PROMPT.casefold())


if __name__ == "__main__":
    unittest.main()
