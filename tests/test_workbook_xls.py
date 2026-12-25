from pathlib import Path

import pytest

from aijson.workbook import Cell, Formula, Sheet, Workbook


def test_xls_scalar_round_trip(tmp_path):
    pytest.importorskip("xlwt")
    pytest.importorskip("xlrd")
    from aijson.workbook_xls import from_xls, to_xls

    book = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "Name"}),
        Cell("B1", value={"type": "number", "value": 12.5}),
        Cell("A2", value={"type": "string", "value": "Ada"}),
        Cell("B2", value={"type": "boolean", "value": True}),
    ])])
    path = tmp_path / "legacy.xls"
    report = to_xls(book, path)
    assert path.exists()
    restored, imported = from_xls(path)
    values = {cell.address: cell.value for cell in restored.sheets[0].cells}
    assert values["B1"]["value"] == 12.5
    assert values["B2"]["value"] is True
    assert not report.lossless
    assert imported.source_format == "xls"


def test_xls_export_strict_rejects_formula_loss(tmp_path):
    pytest.importorskip("xlwt")
    from aijson.workbook_xls import to_xls

    book = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", formula=Formula("=1+2"))
    ])])
    with pytest.raises(ValueError):
        to_xls(book, tmp_path / "strict.xls", strict=True)
