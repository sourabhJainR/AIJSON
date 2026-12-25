import json

import pytest

openpyxl = pytest.importorskip("openpyxl")

from aijson import estimate_layout_tokens, from_xlsx, to_xlsx


def test_xlsx_sparse_layout_formula_lineage_and_roundtrip(tmp_path):
    source = tmp_path / "source.xlsx"
    target = tmp_path / "target.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Forecast"
    ws.append(["Revenue", "Cost", "Margin"])
    ws.append([100, 40, "=A2-B2"])
    ws.append([200, 70, "=A3-B3"])
    ws.row_dimensions[3].hidden = True
    ws.column_dimensions["B"].hidden = True
    ws.column_dimensions["B"].outlineLevel = 1
    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False
    ws.merge_cells("D1:E1")
    wb.save(source)

    document = from_xlsx(source)
    layout = document.metadata["spreadsheet"]["sheets"]["Forecast"]
    assert layout["rows"] == {"3": {"hidden": True}}
    assert layout["columns"]["B"]["hidden"] is True
    assert layout["freeze"] == "A2"
    assert layout["merged"] == ["D1:E1"]
    assert document.records[0].data["Margin"] == {"$formula": "=A2-B2"}
    assert layout["dependencies"]["C2"] == ["A2", "B2"]
    assert layout["dependencies"]["C3"] == ["A3", "B3"]

    to_xlsx(document, target)
    restored = openpyxl.load_workbook(target, data_only=False)
    out = restored["Forecast"]
    assert out.row_dimensions[3].hidden is True
    assert out.column_dimensions["B"].hidden is True
    assert out.column_dimensions["B"].outlineLevel == 1
    assert out["C2"].value == "=A2-B2"
    assert out.freeze_panes == "A2"
    assert "D1:E1" in {str(item) for item in out.merged_cells.ranges}
    restored.close()


def test_default_layout_is_not_repeated_or_serialized():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["A", "B"])
    ws.append([1, 2])
    document_layout = __import__("aijson.spreadsheet", fromlist=["capture_layout"]).capture_layout(
        ws, header_row=1, headers=["A", "B"])
    assert "rows" not in document_layout
    assert "columns" not in document_layout
    assert "merged" not in document_layout
    assert "freeze" not in document_layout
    assert estimate_layout_tokens({})["bytes"] == 2
    wb.close()


def test_formula_dependencies_ignore_cell_like_text():
    from aijson import formula_dependencies
    assert formula_dependencies({"C1": '=A1+B1&"C9"'} ) == {"C1": ["A1", "B1"]}



def test_formula_dependencies_exclude_function_identifiers():
    from aijson import formula_dependencies
    assert formula_dependencies({"B1": "=LOG10(A1)+SUM(C1:C2)"}) == {
        "B1": ["A1", "C1", "C2"]
    }


def test_xlsx_export_handles_typed_values_and_nested_containers(tmp_path):
    from datetime import date
    from aijson.models import Document, Record

    document = Document(records=[Record({
        "when": {"$type": "date", "value": "2026-12-25"},
        "nested": {"items": [1, 2]},
    }, id="2")])
    target = tmp_path / "typed.xlsx"
    to_xlsx(document, target)
    restored = openpyxl.load_workbook(target, data_only=False)
    assert restored.active["A2"].value.date() == date(2026, 12, 25)
    assert restored.active["B2"].value == '{"items":[1,2]}'
    restored.close()


def test_hidden_single_sheet_export_remains_valid(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.sheet_state = "hidden"
    wb.active["A1"] = "value"
    source = tmp_path / "hidden.xlsx"
    target = tmp_path / "visible.xlsx"
    wb.save(source)
    wb.close()
    document = from_xlsx(source)
    to_xlsx(document, target)
    restored = openpyxl.load_workbook(target)
    assert restored.active.sheet_state == "visible"
    restored.close()



@pytest.mark.parametrize("state", ["hidden", "veryHidden"])
def test_selected_hidden_sheet_exports_as_visible_sole_sheet(tmp_path, state):
    source = tmp_path / f"{state}.xlsx"
    target = tmp_path / f"{state}-roundtrip.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Source"
    ws["A1"] = "value"
    ws.sheet_state = state
    wb.save(source)
    wb.close()

    document = from_xlsx(source, sheet="Source")
    assert document.metadata["spreadsheet"]["sheets"]["Source"]["state"] == state
    to_xlsx(document, target)

    restored = openpyxl.load_workbook(target)
    assert len(restored.worksheets) == 1
    assert restored.active.sheet_state == "visible"
    assert restored.active["A1"].value == "value"
    restored.close()
