"""CSV cells written from user text must never start a spreadsheet formula."""

import csv
import io

import pytest

from vanam.export.csvsafe import safe_cell


@pytest.mark.parametrize("lead", ["=", "+", "-", "@", "\t", "\r"])
def test_formula_leads_are_prefixed(lead):
    assert safe_cell(f'{lead}HYPERLINK("x")') == f"'{lead}HYPERLINK(\"x\")"


def test_plain_text_and_numbers_untouched():
    assert safe_cell("sambar") == "sambar"
    assert safe_cell(12) == 12
    assert safe_cell(-3.5) == -3.5
    assert safe_cell(None) is None
    assert safe_cell("") == ""


@pytest.mark.parametrize("num", ["-3.5", "+12", "-0.001", "1e-5"])
def test_numeric_strings_stay_intact(num):
    assert safe_cell(num) == num


def test_roundtrip_through_csv_writer():
    buf = io.StringIO()
    csv.writer(buf).writerow([safe_cell("=1+1"), safe_cell("-7.25")])
    assert buf.getvalue().strip() == "'=1+1,-7.25"
