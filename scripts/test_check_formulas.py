import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_formulas.py"


class FormulaCheckerTests(unittest.TestCase):
    def run_cards(self, cards):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cards.json"
            path.write_text(json.dumps(cards), encoding="utf-8")
            return subprocess.run([sys.executable, "-B", str(SCRIPT), str(path)],
                                  capture_output=True, text=True)

    def test_final_payload_and_render_boundaries(self):
        good = r"[E##[F#1#x\in(0,1\rbrack]] [E##\intop_0^1 f(x)]"
        self.assertEqual(self.run_cards([{"content": "old", "content_wrapped": good}]).returncode, 0)
        result = self.run_cards([{"content": good, "content_wrapped": r"[E##[F#1#a]\allowbreak[F#1#\rbrackv(t)]]"}])
        self.assertEqual(result.returncode, 1)
        self.assertIn("glued_command", result.stdout)
        self.assertIn("content_wrapped", result.stdout)

    def test_render_includes_plain_block_and_unmasked_math(self):
        from check_render import inspect
        src = r"[E##q\rbrackv] [E##z+[F#2#q]\allowbreak[F#2#r]]"
        errors, _, samples = inspect(src, "demo", "content")
        self.assertEqual([e["kind"] for e in errors], ["glued_command"])
        self.assertEqual([s["tex"] for s in samples], [r"q\rbrackv",r"z+q\allowbreak r"])

    def test_split_condition_and_legal_interval(self):
        from check_render import inspect
        bad = r"[E##[F#1#x(a>0]\allowbreak [F#1#\text{时）}]]"
        self.assertEqual([e["kind"] for e in inspect(bad, "demo", "content")[0]],
                         ["chunk_paren_imbalance"])
        good = r"[E##[F#1#x\in(0,1\rbrack]\allowbreak [F#1#\text{说明）}]]"
        self.assertFalse(inspect(good, "demo", "content")[0])

    def test_mobile_condition_matrix(self):
        from check_render import inspect
        for opening, closing, split, bad in [
            ("(", "）", True, True), ("(", ")", True, False),
            ("(", "）", False, True), ("(", ")", False, False),
            ("（", "）", False, False),
        ]:
            with self.subTest(opening=opening, closing=closing, split=split):
                join = r"]\allowbreak [F#1#" if split else ""
                src = "[E##[F#1#v(t)" + opening + "t>0" + join + r"\text{时" + closing + "}]]"
                self.assertEqual(bool(inspect(src, "demo", "content")[0]), bad)

    def test_clean_formula(self):
        result = self.run_cards([{
            "key": "B-1-1",
            "title": "已知 [E##f(t)=e^{-t}u(t)]",
            "content": "---\n① [E##f(t)=e^{-t}u(t)] 是因果信号\n",
        }])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("issues: 0", result.stdout)

    def test_trailing_operator_and_unclosed(self):
        result = self.run_cards([{
            "key": "B-2-1",
            "content": "---\n① [E##r(t) =] 全响应\n② [E##x(t)= 未完\n",
        }])
        self.assertEqual(result.returncode, 1)
        self.assertIn("trailing_operator", result.stdout)
        self.assertIn("unclosed_formula", result.stdout)

    def test_conjugate_star_is_not_trailing_operator(self):
        result = self.run_cards([{
            "key": "B-6-1",
            "content": "---\n① [E##z^*] 是共轭\n",
        }])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_formula_color(self):
        clean = self.run_cards([{
            "key": "B-1-6",
            "content": "---\n① [E##\\textcolor{#d16056}{E_k=\\frac{1}{2}mv^2}]\n",
        }])
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        bad = self.run_cards([{
            "key": "B-1-7",
            "content": "---\n① [E##\\textcolor{#d1605}{x}]\n",
        }])
        self.assertEqual(bad.returncode, 1)
        self.assertIn("invalid_formula_color", bad.stdout)

    def test_cloze_leaks_outside_or_nested(self):
        outside = self.run_cards([{
            "key": "B-1-8",
            "content": "---\n① [F#1#\\text{答案}] 这句漏在挖空外\n",
        }])
        self.assertEqual(outside.returncode, 1)
        self.assertIn("cloze_leak_outside", outside.stdout)
        nested = self.run_cards([{
            "key": "B-1-9",
            "content": "---\n① [F#1#文字 [E##x=1]]\n",
        }])
        self.assertEqual(nested.returncode, 1)
        self.assertIn("nested_formula_in_cloze", nested.stdout)

    def test_nested_cloze_allowbreak_rejected(self):
        result = self.run_cards([{
            "key": "B-1-4",
            "content": "---\n① [E##[F#1#\\text{长文本} \\allowbreak \\text{下一段}]]\n",
        }])
        self.assertEqual(result.returncode, 1)
        self.assertIn("nested_cloze_allowbreak", result.stdout)

    def test_v13_top_level_allowbreak_is_valid(self):
        result = self.run_cards([{
            "key": "B-1-5",
            "content": "---\n① [E##[F#1#\\text{第一块}]\\allowbreak[F#1#\\text{第二块}]]\n",
        }])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("nested_cloze_allowbreak", result.stdout)

    def test_dollar_and_suspicious(self):
        result = self.run_cards([{
            "key": "B-1-2",
            "content": "① 样本值 [E##\\{f(y)\\}]；残留 $x$；[E##e^{N f \\omega \\tau}]",
        }])
        self.assertEqual(result.returncode, 1)
        self.assertIn("dollar_residue", result.stdout)
        self.assertIn("suspicious_formula", result.stdout)


if __name__ == "__main__":
    unittest.main()
