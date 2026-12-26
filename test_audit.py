import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import audit

ROOT = Path(__file__).resolve().parent
ALL_BOTS = [bot for bot, _, _ in audit.BOTS]


def verdicts(text):
    return {r["bot"]: r["allowed"] for r in audit.audit(text)}


def example(name):
    return (ROOT / "examples" / f"{name}.txt").read_text(encoding="utf-8")


def allowed(text, bot="GPTBot"):
    return verdicts(text)[bot]


# Edge cases, also used to check that the browser engine agrees with Python.
CASES = [
    "",
    "User-agent: *\nDisallow: /\n",
    "Disallow: /\nUser-agent: *\n",
    "\ufeffUSER-AGENT : gptbot # c\r\nDISALLOW : / # c\r\n",
    "User-agent: GPTBot/1.0\rDisallow: /\r",
    "User-agent: *\nDisallow:\n",
    "User-agent: *\nDisallow: /\nAllow: /\n",
    "User-agent: *\nDisallow: /*\nAllow: /\n",
    "User-agent: *\nDisallow: /\nAllow: /$\n",
    "User-agent: *\nDisallow: *\n",
    "User-agent: *\nDisallow: /private\n",
    "User-agent: GPTBot\nSitemap: https://example.com/s.xml\n\nUser-agent: ClaudeBot\nDisallow: /\n",
    "User-agent: GPTBot\nAllow: /x\nUser-agent: *\nDisallow: /\n",
    "User-agent: GPTBot\n\nUser-agent: *\nDisallow: /\n",
    "User-agent: GPTBot\nDisallow: /\n\nUser-agent: GPTBot\nAllow: /\n",
    "User-agent: GPT\nDisallow: /\n",
    "User-agent: *\nDisallow: /.\nDisallow: /(\n",
    "<html>not a robots file</html>",
]


class VerdictTests(unittest.TestCase):
    def test_named_group_overrides_star(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: GPTBot\nAllow: /\n"
        self.assertTrue(allowed(text))
        self.assertFalse(allowed(text, "ClaudeBot"))

    def test_named_group_without_matching_rule_does_not_fall_back(self):
        self.assertTrue(allowed("User-agent: *\nDisallow: /\nUser-agent: GPTBot\nDisallow: /x\n"))

    def test_blanket_block(self):
        self.assertEqual(verdicts(example("blanket-block")), dict.fromkeys(ALL_BOTS, False))

    def test_empty_file_allows_all(self):
        self.assertEqual(verdicts(example("empty")), dict.fromkeys(ALL_BOTS, True))

    def test_allow_search_block_training(self):
        result = verdicts(example("allow-search-block-training"))
        for bot, purpose, _ in audit.BOTS:
            self.assertEqual(result[bot], purpose != "training", bot)

    def test_longest_match_wins(self):
        self.assertFalse(allowed("User-agent: *\nAllow: /\nDisallow: /*\n"))
        self.assertTrue(allowed("User-agent: *\nDisallow: /\nAllow: /$\n"))

    def test_tie_goes_to_allow_in_either_order(self):
        self.assertTrue(allowed("User-agent: *\nDisallow: /\nAllow: /\n"))
        self.assertTrue(allowed("User-agent: *\nAllow: /\nDisallow: /\n"))

    def test_case_comments_and_shared_group(self):
        text = "USER-agent: gptBOT # x\nuser-AGENT: claudebot\nDISALLOW: / # y\n"
        self.assertFalse(allowed(text))
        self.assertFalse(allowed(text, "ClaudeBot"))

    def test_repeated_groups_merge(self):
        text = "User-agent: GPTBot\nDisallow: /\nUser-agent: GPTBot\nAllow: /\n"
        self.assertTrue(allowed(text))

    def test_other_records_do_not_split_a_group(self):
        text = "User-agent: GPTBot\nCrawl-delay: 1\nUser-agent: ClaudeBot\nDisallow: /\n"
        self.assertFalse(allowed(text))

    def test_empty_disallow_blocks_nothing(self):
        self.assertTrue(allowed("User-agent: *\nDisallow:\n"))

    def test_partial_token_does_not_match(self):
        self.assertTrue(allowed("User-agent: GPT\nDisallow: /\n"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(ROOT / "audit.py"), *args],
            input=stdin, capture_output=True, text=True,
        )

    def test_file_and_stdin_json(self):
        path = ROOT / "examples" / "blanket-block.txt"
        from_file = self.run_cli(str(path), "--json")
        from_stdin = self.run_cli("--json", stdin=path.read_text())
        self.assertEqual(from_file.returncode, 0)
        self.assertEqual(from_file.stdout, from_stdin.stdout)
        self.assertEqual(len(json.loads(from_file.stdout)["results"]), len(ALL_BOTS))

    def test_table_exits_zero_even_when_blocked(self):
        done = self.run_cli("-", stdin="User-agent: *\nDisallow: /\n")
        self.assertEqual(done.returncode, 0)
        self.assertIn("BLOCKED", done.stdout)

    def test_unreadable_file_is_an_error(self):
        done = self.run_cli("no-such-file")
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot read", done.stderr)


class WebTests(unittest.TestCase):
    html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_prefill_is_the_blanket_block_example(self):
        prefill = re.search(r"<textarea[^>]*>(.*?)</textarea>", self.html, re.S).group(1)
        self.assertEqual(prefill, example("blanket-block"))

    def test_no_external_resources(self):
        self.assertIsNone(re.search(r"<link|\ssrc=|@import|url\(|https?://", self.html))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_browser_engine_matches_python(self):
        engine = re.search(r'<script id="engine">(.*?)</script>', self.html, re.S).group(1)
        program = engine + (
            "\nconst cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            "\nprocess.stdout.write(JSON.stringify(cases.map(audit)));"
        )
        names = ("blanket-block", "allow-search-block-training", "empty")
        cases = CASES + [example(n) for n in names]
        done = subprocess.run(
            ["node", "-e", program], input=json.dumps(cases),
            capture_output=True, text=True, check=True,
        )
        for case, from_js in zip(cases, json.loads(done.stdout), strict=True):
            with self.subTest(case=case):
                self.assertEqual(from_js, audit.audit(case))


if __name__ == "__main__":
    unittest.main()
