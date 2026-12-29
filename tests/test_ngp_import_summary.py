"""Sammanställningen av importprovet (tools/sammanstall_ngp_import.py)."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import sammanstall_ngp_import as summary  # noqa: E402


class SummaryTest(unittest.TestCase):
    ROWS = [{"fil": "a.json", "best": "12", "hoppade": "3", "schema_in": "0", "schema_ut": "1",
             "hoppade_text": "2x egenskap_yta DP_A: Orsak. || 1x egenskap_yta : Saknar kod.",
             "schema_ut_fel": "features[3].properties.namn: fel", "fel_grupper": "4x Linjen korsar sig själv."},
            {"fil": "b.json", "undantag": "KeyError: 'x'"},
            {"fil": "c.json", "best": "5", "hoppade": "0", "hoppade_text": ""}]

    def test_report_lines_are_counted_with_their_number(self):
        counts = summary.report_counts(self.ROWS, "hoppade_text")
        self.assertEqual(counts, {"egenskap_yta DP_A: Orsak.": 2, "egenskap_yta : Saknar kod.": 1})

    def test_summary(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            summary.summarize(self.ROWS)
        text = out.getvalue()
        for expected in ("Planer: 3, varav 1 kraschade", "b.json: KeyError", "best: 17", "hoppade: 3",
                         "features[*].properties.namn: fel", "4  Linjen korsar sig själv.",
                         "Planer utan fel i Kontrollera planen: 1"):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
