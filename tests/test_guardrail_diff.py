import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from guardrail_diff import analyse, render, read_tree  # noqa: E402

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
