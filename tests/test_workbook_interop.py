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
