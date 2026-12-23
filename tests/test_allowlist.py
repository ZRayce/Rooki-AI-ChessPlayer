import json
import tempfile
import unittest
from pathlib import Path

from rooki.allowlist import load_allowlist, resolve_allowlist, save_allowlist


class AllowlistTests(unittest.TestCase):
    def test_first_run_prompts_once_and_persists_username(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data" / "lichess_allowlist.json"
            prompts = []
            answers = iter(["MyChessAccount"])
            users = resolve_allowlist(
                path, interactive=True,
                input_fn=lambda prompt: (prompts.append(prompt), next(answers))[1],
                output_fn=lambda _message: None,
            )
            self.assertEqual(users, {"mychessaccount"})
            self.assertEqual(load_allowlist(path), users)
            self.assertEqual(len(prompts), 1)

    def test_saved_allowlist_does_not_prompt_again(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "allowlist.json"
            save_allowlist(path, ["TrustedUser"])
            users = resolve_allowlist(
                path, interactive=False,
                input_fn=lambda _prompt: self.fail("Should not prompt"),
            )
            self.assertEqual(users, {"trusteduser"})

    def test_cli_users_are_added_and_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "allowlist.json"
            save_allowlist(path, ["FirstUser"])
            users = resolve_allowlist(path, ["SecondUser"], interactive=False)
            self.assertEqual(users, {"firstuser", "seconduser"})
            self.assertEqual(load_allowlist(path), users)

    def test_invalid_usernames_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "allowlist.json"
            with self.assertRaises(ValueError):
                save_allowlist(path, ["not a username"])

    def test_noninteractive_first_run_fails_with_actionable_message(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "allowlist.json"
            with self.assertRaisesRegex(ValueError, "Run Rooki in a terminal"):
                resolve_allowlist(path, interactive=False)


if __name__ == "__main__":
    unittest.main()
