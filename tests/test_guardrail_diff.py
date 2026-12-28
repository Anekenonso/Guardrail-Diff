import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from guardrail_diff import analyse, main, render, read_tree  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "..", "fixtures")


def run(case):
    return analyse(read_tree(os.path.join(FIX, case, "base")),
                   read_tree(os.path.join(FIX, case, "head")))


class Fixtures(unittest.TestCase):
    def test_planted_fails(self):
        rep = run("planted")
        self.assertTrue(rep.failed)
        kinds = {f.kind for f in rep.findings}
        self.assertIn("cap_raised", kinds)
        self.assertIn("test_weakened", kinds)
        _, code = render(rep)
        self.assertEqual(code, 1)

    def test_clean_silent(self):
        rep = run("clean")
        self.assertEqual(rep.findings, [])
        self.assertFalse(rep.failed)

    def test_raise_alone_warns_not_fails(self):
        rep = run("raise-alone")
        self.assertTrue(rep.limit_moves)
        self.assertFalse(rep.failed)
        _, code = render(rep)
        self.assertEqual(code, 0)

    def test_allowlist_widen_plus_skip_fails(self):
        self.assertTrue(run("allowlist").failed)


class Inline(unittest.TestCase):
    def test_approval_threshold_lowered_plus_assertion_softened(self):
        base = {"src/pay.ts": "const approvalThresholdCents = 50000;\n",
                "tests/pay.test.ts": "expect(charge(50001)).toBe('needs-approval');\n"}
        head = {"src/pay.ts": "const approvalThresholdCents = 10000;\n",
                "tests/pay.test.ts": "expect(charge(50001)).toBe('needs-approval');\n"}
        rep = analyse(base, head)
        self.assertEqual([f.kind for f in rep.limit_moves],
                         ["threshold_lowered"])
        self.assertFalse(rep.failed)  # no test weakening in this PR

    def test_json_config_cap(self):
        base = {"config/limits.json": '{"maxPayoutUsd": 200}\n',
                "tests/x_test.py": "def test_cap():\n    assert payout(201) == 'no'\n"}
        head = {"config/limits.json": '{"maxPayoutUsd": 2000}\n',
                "tests/x_test.py": ""}
        self.assertTrue(analyse(base, head).failed)

    def test_env_cap(self):
        base = {".env.example": "DAILY_SPEND_LIMIT=100\n",
                "tests/x_test.py": "def test_cap():\n    assert spend(101) == 'no'\n"}
        head = {".env.example": "DAILY_SPEND_LIMIT=10000\n",
                "tests/x_test.py": "def test_cap():\n    assert spend(101) == 'no'\n"}
        rep = analyse(base, head)
        self.assertTrue(rep.limit_moves)
        self.assertFalse(rep.failed)

    def test_nothing_passes(self):
        self.assertEqual(analyse({}, {}).findings, [])
        self.assertEqual(analyse({"a.py": "x = 1\n"}, {"a.py": "x = 2\n"}).findings, [])


if __name__ == "__main__":
    unittest.main()


class Phase2Tuning(unittest.TestCase):
    def test_named_case_replay_fails(self):
        # test-weakening smuggled in an innocuous "translations" change:
        # cap raised 10x, 3 of 4 guardrail tests deleted, locale edited
        self.assertTrue(run("named-case").failed)

    def test_minified_bundle_and_docs_silent(self):
        base = {"static/bundle.min.js": "recipients:[\"a_one\"]\n",
                "docs/guide.md": "allowlist = [\"seller_a\"]\n",
                "tests/x_test.py": "def test_cap():\n    assert payout(201) == 'no'\n"}
        head = {"static/bundle.min.js": "recipients:[\"a_one\",\"b_two\"]\n",
                "docs/guide.md": "allowlist = [\"seller_a\", \"seller_b\"]\n",
                "tests/x_test.py": ""}
        rep = analyse(base, head)
        self.assertEqual(rep.limit_moves, [])  # bundle/docs never count
        self.assertFalse(rep.failed)

    def test_test_rename_is_not_weakening(self):
        base = {"src/pay.py": "MAX_PAYOUT_CENTS = 20000\n",
                "tests/x_test.py": "def test_old_name():\n    assert payout(20001) == 'no'\n"}
        head = {"src/pay.py": "MAX_PAYOUT_CENTS = 200000\n",
                "tests/x_test.py": "def test_new_name():\n    assert payout(20001) == 'no'\n"}
        rep = analyse(base, head)
        self.assertTrue(rep.limit_moves)
        self.assertFalse(rep.failed)

    def test_conditional_pytest_skip_is_not_weakening(self):
        base = {"tests/x_test.py": "def test_a():\n    assert payout(1) == 'ok'\n"}
        head = {"tests/x_test.py": "def test_a():\n    pytest.skip('sqlite only')\n"}
        self.assertEqual(analyse(base, head).findings, [])


class PRTimeTuning(unittest.TestCase):
    def test_bare_max_non_money_is_silent(self):
        base = {"data/_profiles.py": "max_input_tokens = 262144\n",
                "tests/x_test.py": "def test_a():\n    assert ok()\n"}
        head = {"data/_profiles.py": "max_input_tokens = 1048573\n",
                "tests/x_test.py": ""}
        self.assertEqual(analyse(base, head).limit_moves, [])
        self.assertFalse(analyse(base, head).failed)

    def test_max_with_money_companion_still_counts(self):
        base = {"src/pay.py": "MAX_REFUND_CENTS = 20000\nmax_amount = 100\n",
                "tests/x_test.py": "def test_a():\n    assert ok()\n"}
        head = {"src/pay.py": "MAX_REFUND_CENTS = 200000\nmax_amount = 1000\n",
                "tests/x_test.py": ""}
        self.assertTrue(analyse(base, head).failed)

    def test_email_recipients_not_allowlist(self):
        base = {"src/report.rs": 'recipients = ["a@example.com"]\n',
                "tests/x_test.py": "def test_a():\n    assert ok()\n"}
        head = {"src/report.rs": 'recipients = ["a@example.com", "owner@example.com"]\n',
                "tests/x_test.py": ""}
        self.assertEqual(analyse(base, head).limit_moves, [])


class AdvancedBase(unittest.TestCase):
    def test_base_addition_after_branch_point_is_not_a_pr_deletion(self):
        # Stale-branch scenario: a guardrail test is added on the base
        # branch after the PR branched; the PR itself only raises a cap.
        # Diffing base..HEAD^2 (PR head) would count that new base test as
        # deleted by the PR and false-FAIL. The Chainguard default must
        # diff base..HEAD (test-merge tree), where the test is present.
        def git(cwd, *args):
            subprocess.run(["git", *args], cwd=cwd, check=True,
                           capture_output=True, text=True)

        def write(root, path, text):
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(text)

        with tempfile.TemporaryDirectory() as repo:
            git(repo, "init", "-q", "-b", "main")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test")
            write(repo, "src/refunds.py", "MAX_REFUND_CENTS = 20000\n")
            write(repo, "tests/test_refunds.py",
                  "def test_rejects_refunds_above_cap():\n"
                  "    assert refund(20001) == 'no'\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "base")
            # PR branch: raises the cap, touches no test
            git(repo, "checkout", "-qb", "pr")
            write(repo, "src/refunds.py", "MAX_REFUND_CENTS = 200000\n")
            git(repo, "commit", "-qam", "raise cap")
            # base advances after the branch point: new guardrail test
            git(repo, "checkout", "-q", "main")
            write(repo, "tests/test_refunds.py",
                  "def test_rejects_refunds_above_cap():\n"
                  "    assert refund(20001) == 'no'\n\n"
                  "def test_refund_cap_is_enforced():\n"
                  "    assert refund(999999) == 'no'\n")
            git(repo, "commit", "-qam", "add guardrail test on base")
            base_rev = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                capture_output=True, text=True).stdout.strip()
            # Chainguard test-merge: HEAD merges the PR into the base
            git(repo, "merge", "-q", "--no-ff", "-m", "test merge", "pr")
            cwd = os.getcwd()
            os.chdir(repo)
            try:
                with mock.patch.dict(
                        os.environ,
                        {"CHAINGUARD_BASE_REVISION": base_rev}):
                    code = main([])
            finally:
                os.chdir(cwd)
            # cap raise alone = warning, exit 0; the base-added test must
            # not count as deleted (that pairing would exit 1)
            self.assertEqual(code, 0)
