import pytest

from aijson import (
    Cell, Formula, Sheet, Workbook, analyze_formula, apply_workbook_patch,
    diff_workbooks, read_workbook_google_sheets, tokenize_formula,
    translate_formula, write_workbook_google_sheets,
)


def test_formula_tokenizer_accepts_numbers_and_single_comparisons():
    tokens = tokenize_formula("=A1+12.5E-2")
    assert [item["value"] for item in tokens if item["type"] != "operator"] == ["A1", "12.5E-2"]
    report = analyze_formula("=TODAY()>A1")
    assert report["volatile"] == ["TODAY"]
    assert translate_formula("=A1+1", rows=1, columns=1) == "=B2+1"


def test_workbook_patch_preserves_sheet_reordering():
    before = Workbook(sheets=[
        Sheet(id="a", name="Alpha"), Sheet(id="b", name="Beta"), Sheet(id="c", name="Gamma")
    ])
    after = Workbook(sheets=[
        Sheet(id="c", name="Gamma"), Sheet(id="a", name="Alpha"), Sheet(id="b", name="Beta")
    ])
    patch = diff_workbooks(before, after)
    result = apply_workbook_patch(before, patch)
    assert [sheet.id for sheet in result.sheets] == ["c", "a", "b"]


def test_workbook_patch_reorders_when_sheets_are_added_and_removed():
    before = Workbook(sheets=[Sheet(id="a", name="Alpha"), Sheet(id="b", name="Beta")])
    after = Workbook(sheets=[Sheet(id="c", name="Gamma"), Sheet(id="b", name="Beta")])
    result = apply_workbook_patch(before, diff_workbooks(before, after))
    assert [sheet.id for sheet in result.sheets] == ["c", "b"]


def test_google_sheets_grid_properties_use_api_field_names():
    book = Workbook(sheets=[Sheet(id="1", name="Data", dimensions={
        "row_count": 100, "column_count": 12, "frozen_row_count": 2,
        "frozen_column_count": 1, "hide_gridlines": True,
    })])
    resource, _ = write_workbook_google_sheets(book)
    grid = resource["sheets"][0]["properties"]["gridProperties"]
    assert grid == {
        "rowCount": 100, "columnCount": 12, "frozenRowCount": 2,
        "frozenColumnCount": 1, "hideGridlines": True,
    }
    restored, _ = read_workbook_google_sheets(resource)
    assert restored.sheets[0].dimensions["frozen_row_count"] == 2


def test_ods_sparse_export_and_datetime_round_trip(tmp_path):
    pytest.importorskip("odf")
    from aijson import read_workbook_ods, write_workbook_ods

    book = Workbook(sheets=[Sheet(id="s", name="Sparse", cells=[
        Cell("A1", value={"type": "string", "value": "start"}),
        Cell("B2", value={"type": "datetime", "value": "2026-12-25T10:30:00"}),
        Cell("XFD1048576", value={"type": "number", "value": 7}),
    ])])
    target = tmp_path / "sparse.ods"
    write_workbook_ods(book, target)
    assert target.stat().st_size < 100_000
    restored, _ = read_workbook_ods(target)
    values = {cell.address: cell.value for cell in restored.sheets[0].cells}
    assert values["B2"]["type"] == "datetime"
    assert values["XFD1048576"]["value"] == 7


def test_ods_import_expands_repeated_rows(tmp_path):
    odf = pytest.importorskip("odf")
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableRow, TableCell
    from odf.text import P
    from aijson import read_workbook_ods

    doc = OpenDocumentSpreadsheet()
    table = Table(name="Repeated")
    row = TableRow()
    cell = TableCell(valuetype="string")
    cell.addElement(P(text="same"))
    row.addElement(cell)
    row.setAttribute("numberrowsrepeated", "3")
    table.addElement(row)
    doc.spreadsheet.addElement(table)
    path = tmp_path / "repeated.ods"
    doc.save(str(path))
    book, _ = read_workbook_ods(path)
    assert [cell.address for cell in book.sheets[0].cells] == ["A1", "A2", "A3"]
