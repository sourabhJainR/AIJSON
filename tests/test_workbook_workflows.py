import pytest

from aijson import Cell, Formula, Sheet, Workbook
from aijson.workbook_workflows import (
    approve_transform, explain_formula, infer_schema, preview_transform, profile_range, query_range, validate_range,
)


def sample():
    return Workbook(sheets=[Sheet(id="s", name="Sales", cells=[
        Cell("A1", value={"type": "string", "value": "Region"}),
        Cell("B1", value={"type": "string", "value": "Revenue"}),
        Cell("A2", value={"type": "string", "value": "West"}),
        Cell("B2", value={"type": "number", "value": 10}),
        Cell("A3", value={"type": "string", "value": "East"}),
        Cell("B3", value={"type": "number", "value": 12}),
        Cell("A4", value={"type": "string", "value": "North"}),
        Cell("B4", value={"type": "number", "value": 11}),
        Cell("A5", value={"type": "string", "value": "South"}),
        Cell("B5", value={"type": "number", "value": 1000}),
        Cell("A6", value={"type": "string", "value": "Central"}),
        Cell("B6", value={"type": "number", "value": 13}),
        Cell("A7", value={"type": "string", "value": "Coastal"}),
        Cell("B7", value={"type": "number", "value": 14}),
        Cell("A8", value={"type": "string", "value": "Metro"}),
        Cell("B8", value={"type": "number", "value": 15}),
        Cell("C2", formula=Formula("=B2*2")),
    ])])


def test_query_returns_sheet_and_cell_provenance():
    result = query_range(sample(), sheet="Sales", reference="A2:B3")
    assert result["values"] == [["West", 10], ["East", 12]]
    assert result["provenance"][0] == [
        {"sheet": "Sales", "cell": "A2"}, {"sheet": "Sales", "cell": "B2"}
    ]


def test_profile_reports_types_and_numeric_outliers():
    result = profile_range(sample(), sheet="Sales", reference="B2:B8")
    assert result["numeric"]["count"] == 7
    assert result["numeric_outliers_iqr"][0]["value"] == 1000


def test_transform_requires_approval_and_is_reversible_by_patch():
    book = sample()
    preview = preview_transform(book, [
        {"op": "set_value", "sheet": "Sales", "address": "B2", "value": 20}
    ])
    assert preview["requires_approval"] is True
    assert book.sheets[0].cells[3].value["value"] == 10
    with pytest.raises(PermissionError):
        approve_transform(book, preview)
    changed = approve_transform(book, preview, approved=True)
    assert next(c for c in changed.sheets[0].cells if c.address == "B2").value["value"] == 20
    with pytest.raises(ValueError, match="changed after preview"):
        approve_transform(changed, preview, approved=True)


def test_formula_explanation_is_lexical_only():
    result = explain_formula("=TODAY()+A1")
    assert result["volatile"] == ["TODAY"]
    assert result["calculation"] == "not_performed"


def test_presentation_transform_is_previewed_and_applied_only_after_approval():
    book = sample()
    book.styles["4"] = [0, 0, 0, 0, 0, 0, 0, 0, 0]
    preview = preview_transform(book, [
        {"op": "set_style", "sheet": "Sales", "address": "B2", "value": "4"},
        {"op": "set_hyperlink", "sheet": "Sales", "address": "A2",
         "value": {"target": "https://example.com"}},
        {"op": "set_comment", "sheet": "Sales", "address": "A2",
         "value": {"text": "Reviewed", "author": "QA"}},
        {"op": "set_sheet_property", "sheet": "Sales", "property": "print_settings",
         "value": {"page_setup": {"orientation": "landscape"}}},
    ])
    assert preview["change_count"] == 3
    assert preview["requires_approval"] is True
    updated = approve_transform(book, preview, approved=True)
    from aijson import apply_workbook_patch, workbook_digest
    restored = apply_workbook_patch(updated, preview["undo_patch"])
    assert workbook_digest(restored) == workbook_digest(book)
    styled = next(cell for cell in updated.sheets[0].cells if cell.address == "B2")
    annotated = next(cell for cell in updated.sheets[0].cells if cell.address == "A2")
    assert styled.style_id == "4"
    assert annotated.hyperlink["target"] == "https://example.com"
    assert annotated.comment["text"] == "Reviewed"
    assert updated.sheets[0].print_settings["page_setup"]["orientation"] == "landscape"
    assert next(cell for cell in book.sheets[0].cells if cell.address == "B2").style_id is None


def test_schema_inference_and_quality_rules_are_offline_and_provenance_backed():
    book = sample()
    schema = infer_schema(book, sheet="Sales", reference="A1:B8")
    assert schema["fields"][0]["inferred_type"] == "string"
    assert schema["fields"][1]["inferred_type"] == "number"
    quality = validate_range(book, sheet="Sales", reference="A1:B8", rules={
        "Region": {"required": True, "type": "string"},
        "Revenue": {"required": True, "type": "number", "min": 0, "max": 500},
    })
    assert quality["valid"] is False
    assert any(issue["code"] == "MAX" and issue["cell"] == "B5"
               for issue in quality["issues"])


def test_query_provenance_keeps_implicit_blank_coordinates():
    book = Workbook(sheets=[Sheet(id="s", name="Sales", cells=[
        Cell("A1", value={"type": "string", "value": "Name"}),
        Cell("C1", value={"type": "string", "value": "Amount"}),
        Cell("A2", value={"type": "string", "value": "Ada"}),
        Cell("C2", value={"type": "number", "value": 12}),
    ])])
    result = query_range(book, sheet="Sales", reference="A1:C2")
    assert result["values"] == [["Name", None, "Amount"], ["Ada", None, 12]]
    assert result["provenance"][1] == [
        {"sheet": "Sales", "cell": "A2"},
        {"sheet": "Sales", "cell": "B2"},
        {"sheet": "Sales", "cell": "C2"},
    ]


def test_validation_reports_correct_cells_after_blank_columns():
    book = Workbook(sheets=[Sheet(id="s", name="Sales", cells=[
        Cell("A1", value={"type": "string", "value": "Name"}),
        Cell("C1", value={"type": "string", "value": "Amount"}),
        Cell("A2", value={"type": "string", "value": "Ada"}),
        Cell("C2", value={"type": "string", "value": "not-a-number"}),
    ])])
    result = validate_range(book, sheet="Sales", reference="A1:C2",
                            rules={"Amount": {"type": "number"}})
    assert result["issues"][0]["cell"] == "C2"


def test_workflow_ranges_are_bounded_before_materialization():
    book = sample()
    with pytest.raises(ValueError, match="configured cell limit"):
        query_range(book, sheet="Sales", reference="A1:XFD1048576")
    with pytest.raises(ValueError, match="max_cells"):
        query_range(book, sheet="Sales", reference="A1", max_cells=0)


def test_validation_rules_are_checked_even_without_data_rows():
    book = Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "Amount"}),
    ])])
    with pytest.raises(ValueError, match="unsupported validation type"):
        validate_range(book, sheet="Data", reference="A1:A1",
                       rules={"Amount": {"type": "not-a-type"}})
