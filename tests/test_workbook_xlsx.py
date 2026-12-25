from openpyxl import Workbook as OpenpyxlWorkbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from aijson import read_workbook_xlsx, write_workbook_xlsx


def build_source(path):
    book = OpenpyxlWorkbook()
    ws = book.active
    ws.title = "Sales"
    ws["A1"] = "Item"
    ws["B1"] = "Amount"
    ws["A2"] = "Widget"
    ws["B2"] = 12
    ws["B3"] = 30
    ws["B4"] = "=SUM(B2:B3)"
    ws["A1"].font = Font(bold=True)
    ws["A1"].fill = PatternFill("solid", fgColor="FFFF00")
    ws.merge_cells("D1:E1")
    ws.freeze_panes = "A2"
    ws.column_dimensions["A"].width = 24
    ws.row_dimensions[1].height = 28
    ws.auto_filter.ref = "A1:B3"
    validation = DataValidation(type="whole", operator="greaterThan", formula1="0")
    ws.add_data_validation(validation)
    validation.add("B2:B3")
    hidden = book.create_sheet("Hidden")
    hidden.sheet_state = "hidden"
    book.save(path)


def test_xlsx_workbook_import_and_rebuild_preserves_common_features(tmp_path):
    source = tmp_path / "source.xlsx"
    output = tmp_path / "output.xlsx"
    build_source(source)
    model, imported = read_workbook_xlsx(source, preserve_package=False)
    assert [sheet.name for sheet in model.sheets] == ["Sales", "Hidden"]
    sales = model.sheets[0]
    assert sales.visibility == "visible"
    assert "D1:E1" in sales.merges
    assert sales.dimensions["freeze_panes"] == "A2"
    assert sales.dimensions["column_dimensions"]["A"]["width"] == 24
    assert sales.validations[0]["type"] == "whole"
    assert next(c for c in sales.cells if c.address == "B4").formula.expression == "=SUM(B2:B3)"
    assert model.styles

    exported = write_workbook_xlsx(model, output)
    assert "formula expressions" in exported.preserved
    result = load_workbook(output, data_only=False)
    ws = result["Sales"]
    assert ws["B4"].value == "=SUM(B2:B3)"
    assert ws["A1"].font.bold is True
    assert ws["A1"].fill.fgColor.rgb.endswith("FFFF00")
    assert "D1:E1" in {str(x) for x in ws.merged_cells.ranges}
    assert ws.freeze_panes == "A2"
    assert ws.column_dimensions["A"].width == 24
    assert len(ws.data_validations.dataValidation) == 1
    assert result["Hidden"].sheet_state == "hidden"


def test_unchanged_xlsx_can_round_trip_original_package_exactly(tmp_path):
    source = tmp_path / "source.xlsx"
    output = tmp_path / "output.xlsx"
    build_source(source)
    model, report = read_workbook_xlsx(source)
    assert "original OOXML package (opaque, inert)" in report.preserved
    write_workbook_xlsx(model, output)
    assert source.read_bytes() == output.read_bytes()


def test_xlsx_package_size_limit_is_checked(tmp_path):
    from aijson.workbook_xlsx import _check_package
    path = tmp_path / "large.xlsx"
    path.write_bytes(b"x" * (64 * 1024 * 1024 + 1))
    try:
        _check_package(path)
    except ValueError as exc:
        assert "compressed-size" in str(exc)
    else:
        raise AssertionError("expected package size rejection")



def test_export_makes_first_sheet_visible_when_all_source_sheets_are_hidden(tmp_path):
    from aijson.workbook import Sheet, Workbook
    from aijson.workbook_xlsx import to_xlsx

    model = Workbook(sheets=[
        Sheet(id="sheet-1", name="HiddenOne", visibility="hidden"),
        Sheet(id="sheet-2", name="HiddenTwo", visibility="very_hidden"),
    ])
    target = tmp_path / "all-hidden.xlsx"
    report = to_xlsx(model, target, preserve_opaque_package=False)

    restored = load_workbook(target)
    assert any(sheet.sheet_state == "visible" for sheet in restored.worksheets)
    assert restored["HiddenOne"].sheet_state == "visible"
    assert restored["HiddenTwo"].sheet_state == "veryHidden"
    assert "first worksheet made visible (Excel workbook requirement)" in report.transformed
    restored.close()
