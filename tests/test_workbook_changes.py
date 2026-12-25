import pytest
from aijson import Cell, Formula, Sheet, Workbook, PatchConflict, apply_workbook_patch, diff_workbooks, invert_workbook_patch, workbook_digest

def sample():
    return Workbook(id="demo", sheets=[Sheet(id="s1",name="Forecast",cells=[
        Cell("A1",value={"type":"number","value":10}),Cell("B1",formula=Formula("=A1*2"))
    ],dimensions={"freeze_panes":"A2"})])

def test_diff_apply_undo():
    before=sample(); after=Workbook.from_dict(before.to_dict())
    after.sheets[0].cells[0].value={"type":"number","value":15}
    after.sheets[0].dimensions={}
    after.sheets[0].cells.append(Cell("C1",value={"type":"string","value":"new"}))
    patch=diff_workbooks(before,after); applied=apply_workbook_patch(before,patch)
    assert workbook_digest(applied)==workbook_digest(after)
    restored=apply_workbook_patch(applied,invert_workbook_patch(before,patch))
    assert workbook_digest(restored)==workbook_digest(before)

def test_stale_patch_rejected_and_input_unchanged():
    before=sample(); patch=diff_workbooks(before,sample()); changed=sample()
    changed.sheets[0].cells[0].value={"type":"number","value":11}
    with pytest.raises(PatchConflict): apply_workbook_patch(changed,patch)
    assert before.sheets[0].cells[0].value["value"]==10

def test_patch_is_deterministic():
    before=sample(); after=sample(); after.sheets[0].cells[0].value={"type":"number","value":12}
    assert diff_workbooks(before,after)==diff_workbooks(before,after)
