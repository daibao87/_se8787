import doctest
import unittest
from datetime import date
from pathlib import Path

import twbiz

VECTORS = Path(__file__).with_name("vectors.tsv")


def run(function: str, value: str, option: str) -> str:
    try:
        if function == "tax_id":
            return str(twbiz.is_valid_tax_id(value)).lower()
        if function == "format_date":
            return twbiz.format_roc_date(date.fromisoformat(value), option)
        if function == "parse_date":
            return twbiz.parse_roc_date(value).isoformat()
        if function == "numeral":
            return twbiz.to_financial_numeral(int(value))
    except ValueError:
        return "error"
    raise AssertionError(f"unknown function {function}")


class TwbizTest(unittest.TestCase):
    def test_shared_vectors(self):
        rows = VECTORS.read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(rows), 50)
        for row in rows:
            function, value, option, expected = row.split("\t")
            with self.subTest(function=function, value=value, option=option):
                self.assertEqual(run(function, value, option), expected)

    def test_format_amount(self):
        self.assertEqual(twbiz.format_amount(12345), "新臺幣壹萬貳仟參佰肆拾伍元整")
        self.assertEqual(twbiz.format_amount(0), "新臺幣零元整")

    def test_rejects_non_integers(self):
        for value in (1.5, "100", True, None):
            with self.subTest(value=value), self.assertRaises(TypeError):
                twbiz.to_financial_numeral(value)

    def test_rejects_unknown_style(self):
        with self.assertRaises(ValueError):
            twbiz.format_roc_date(date(2026, 1, 1), "iso")

    def test_docstring_examples(self):
        result = doctest.testmod(twbiz)
        self.assertGreater(result.attempted, 0)
        self.assertEqual(result.failed, 0)


if __name__ == "__main__":
    unittest.main()
