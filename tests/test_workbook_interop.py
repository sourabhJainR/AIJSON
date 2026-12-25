import pytest
pytest.importorskip("odf")
from aijson import Cell, Formula, Sheet, Workbook, read_workbook_ods, write_workbook_ods, read_workbook_google_sheets, write_workbook_google_sheets

def test_ods_scalar_roundtrip(tmp_path):
    book=Workbook(sheets=[Sheet(id="s",name="Data",cells=[
        Cell("A1",value={"type":"string","value":"Name"}),Cell("B1",value={"type":"number","value":12.5}),
        Cell("A2",value={"type":"string","value":"Item"}),Cell("B2",value={"type":"boolean","value":True})
    ])])
    path=tmp_path/"data.ods"; write_workbook_ods(book,path); restored,report=read_workbook_ods(path)
    vals={c.address:c.value for c in restored.sheets[0].cells}
    assert vals["B1"]["value"]==12.5 and vals["B2"]["value"] is True
    assert report.source_format=="ods"

def test_google_sheets_resource_roundtrip():
    book=Workbook(id="123",title="Test",sheets=[Sheet(id="1",name="Data",cells=[
        Cell("A1",value={"type":"string","value":"x"}),Cell("B1",formula=Formula("=A1"))
    ])])
    resource,_=write_workbook_google_sheets(book); restored,_=read_workbook_google_sheets(resource)
    assert restored.sheets[0].cells[0].value["value"]=="x"
    assert restored.sheets[0].cells[1].formula.expression=="=A1"


def test_google_sheets_import_preserves_all_grid_data_offsets():
    resource = {
        "properties": {"title": "Offset test"},
        "sheets": [{
            "properties": {"sheetId": 1, "title": "Data"},
            "data": [
                {"startRow": 1, "startColumn": 1, "rowData": [
                    {"values": [{"userEnteredValue": {"stringValue": "B2"}}]}
                ]},
                {"startRow": 4, "startColumn": 2, "rowData": [
                    {"values": [{"userEnteredValue": {"numberValue": 25}}]}
                ]},
            ],
        }],
    }
    restored, _ = read_workbook_google_sheets(resource)
    values = {cell.address: cell.value["value"] for cell in restored.sheets[0].cells}
    assert values == {"B2": "B2", "C5": 25}


def test_google_sheets_export_preserves_sparse_origin_and_bounds_expansion():
    sparse = Workbook(sheets=[Sheet(id="1", name="Data", cells=[
        Cell("B2", value={"type": "string", "value": "near"}),
        Cell("C5", value={"type": "number", "value": 25}),
    ])])
    resource, _ = write_workbook_google_sheets(sparse)
    grid = resource["sheets"][0]["data"][0]
    assert (grid["startRow"], grid["startColumn"]) == (1, 1)
    restored, _ = read_workbook_google_sheets(resource)
    assert {cell.address for cell in restored.sheets[0].cells} == {"B2", "C5"}

    huge = Workbook(sheets=[Sheet(id="1", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "near"}),
        Cell("XFD1048576", value={"type": "string", "value": "far"}),
    ])])
    import pytest
    with pytest.raises(ValueError, match="dense GridData cell limit"):
        write_workbook_google_sheets(huge, max_cells=100)


def test_google_sheets_import_is_bounded_and_checks_offsets():
    resource = {"sheets": [{
        "properties": {"sheetId": 1, "title": "Data"},
        "data": [{"startRow": 0, "startColumn": 0, "rowData": [
            {"values": [{"userEnteredValue": {"stringValue": "a"}},
                        {"userEnteredValue": {"stringValue": "b"}}]}
        ]}],
    }]}
    with pytest.raises(ValueError, match="configured cell limit"):
        read_workbook_google_sheets(resource, max_cells=1)
    resource["sheets"][0]["data"][0]["startColumn"] = 16_384
    with pytest.raises(ValueError, match="column offset"):
        read_workbook_google_sheets(resource)


def test_google_sheets_export_rejects_invalid_cell_limit():
    book = Workbook(sheets=[Sheet(id="1", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "x"})
    ])])
    with pytest.raises(ValueError, match="max_cells"):
        write_workbook_google_sheets(book, max_cells=0)
