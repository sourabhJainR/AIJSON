from io import StringIO

import pytest

from aijson.workbook import Cell, Formula, Sheet, Workbook
from aijson.workbook_interchange import (
    iter_delimited_rows, read_delimited_workbook, read_html_tables,
    write_delimited_workbook, write_html_table,
)


def test_csv_streaming_and_formula_text_round_trip():
    source = StringIO('name,value\nAda,=1+2\nLinus,42\n')
    rows = iter_delimited_rows(source)
    assert next(rows) == ["name", "value"]
    workbook, report = read_delimited_workbook(StringIO('name,value\nAda,=1+2\n'))
    assert workbook.sheets[0].cells[-1].value["value"] == "=1+2"
    assert not report.lossless
    output = StringIO()
    write_delimited_workbook(workbook, output)
    assert output.getvalue() == "name,value\nAda,'=1+2\n"


def test_tsv_and_limits():
    workbook, _ = read_delimited_workbook(StringIO("a\tb\n1\t2\n"), delimiter="\t")
    output = StringIO()
    write_delimited_workbook(workbook, output, delimiter="\t")
    assert output.getvalue() == "a\tb\n1\t2\n"
    with pytest.raises(ValueError):
        read_delimited_workbook(StringIO("a,b\n1,2\n"), max_cells=2)


def test_html_tables_escape_output_and_ignore_active_content():
    books, report = read_html_tables(StringIO(
        '<script>alert(1)</script><table><tr><th>Name</th></tr>'
        '<tr><td>&lt;img src=x onerror=1&gt;</td></tr></table>'
    ))
    assert len(books) == 1
    assert books[0].sheets[0].cells[0].value["value"] == "Name"
    assert not report.lossless
    output = StringIO()
    write_html_table(books[0], output)
    assert "&lt;img src=x onerror=1&gt;" in output.getvalue()
    assert "<img src=x" not in output.getvalue()


def test_delimited_export_strict_mode_rejects_loss():
    workbook = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", formula=Formula("=1+2"))
    ])])
    with pytest.raises(ValueError):
        write_delimited_workbook(workbook, StringIO(), strict=True)


def test_csv_formula_injection_is_neutralized_by_default():
    workbook = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "=HYPERLINK(\"https://evil.example\")"}),
        Cell("A2", value={"type": "string", "value": "  @SUM(1,2)"}),
        Cell("A3", value={"type": "number", "value": -42}),
        Cell("A4", formula=Formula("=1+2")),
    ])])
    output = StringIO()
    write_delimited_workbook(workbook, output)
    assert output.getvalue() == "'=HYPERLINK(\"https://evil.example\")\n\"'  @SUM(1,2)\"\n-42\n'=1+2\n"
    unsafe = StringIO()
    report = write_delimited_workbook(workbook, unsafe, safe=False)
    assert "=1+2" in unsafe.getvalue()
    assert any(issue.code == "CSV_FORMULA_INJECTION_RISK" for issue in report.unsupported)


def test_html_export_rejects_sparse_unbounded_rectangle():
    workbook = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "safe"}),
        Cell("XFD1048576", value={"type": "string", "value": "far"}),
    ])])
    with pytest.raises(ValueError, match="HTML export cell limit"):
        write_html_table(workbook, StringIO(), max_cells=100)


def test_html_suppresses_active_content_and_enforces_size_limits():
    with pytest.raises(ValueError, match="byte limit"):
        read_html_tables(StringIO("<table></table>"), max_bytes=4)
    books, _ = read_html_tables(StringIO(
        "<table><tr><td>safe<script>secret()</script>text</td></tr></table>"
    ))
    assert books[0].sheets[0].cells[0].value["value"] == "safetext"
