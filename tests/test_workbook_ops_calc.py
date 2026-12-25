from aijson.workbook import Cell, Formula, Sheet, Workbook
from aijson.workbook_calc import calculate_sheet, calculate_workbook
from aijson.workbook_ops import (
    append_rows, filter_rows, get_cell, iter_range, set_formula, set_value,
    sort_rows, workbook_from_records, workbook_to_records,
)


def test_sparse_cell_operations_and_record_conversion():
    sheet = Sheet(id="s", name="Data")
    append_rows(sheet, [["Name", "Score"], ["Ada", 90], ["Linus", 85]])
    assert get_cell(sheet, "B2").value["value"] == 90
    assert [[cell.value["value"] if cell else None for cell in row]
            for row in iter_range(sheet, "A1:B3")][1] == ["Ada", 90]
    assert filter_rows(sheet, "A2:B3", lambda row: row[1] >= 90) == [["Ada", 90]]
    assert sort_rows(sheet, "A2:B3", key_column=1, reverse=True)[0] == ["Ada", 90]

    doc = workbook_to_records(workbook_from_records(
        [{"name": "Ada", "score": 90}, {"name": "Linus", "score": 85}]
    ))
    assert [record.data for record in doc.records] == [
        {"name": "Ada", "score": 90}, {"name": "Linus", "score": 85}
    ]


def test_set_value_replaces_existing_cell_and_formula():
    sheet = Sheet(id="s", name="Calc")
    set_value(sheet, "A1", 2)
    set_value(sheet, "A1", 3)
    set_formula(sheet, "B1", "=A1*4")
    assert len(sheet.cells) == 2
    assert get_cell(sheet, "A1").value["value"] == 3


def test_safe_formula_calculation_supports_references_ranges_and_functions():
    sheet = Sheet(id="s", name="Calc")
    set_value(sheet, "A1", 10)
    set_value(sheet, "A2", 20)
    set_formula(sheet, "A3", "=SUM(A1:A2)")
    set_formula(sheet, "B1", "=A3/2+5")
    set_formula(sheet, "B2", '=IF(B1>=15,"ok","no")')
    results = calculate_sheet(sheet)
    assert results["A3"] == {"type": "number", "value": 30}
    assert results["B1"] == {"type": "number", "value": 20}
    assert results["B2"] == {"type": "string", "value": "ok"}


def test_formula_engine_fails_closed_for_unsupported_and_circular_formulas():
    sheet = Sheet(id="s", name="Calc")
    set_formula(sheet, "A1", "=WEBSERVICE(\"https://example.com\")")
    set_formula(sheet, "A2", "=A3")
    set_formula(sheet, "A3", "=A2")
    results = calculate_sheet(sheet)
    assert results["A1"]["type"] == "error"
    assert results["A2"]["type"] == "error"
    assert results["A3"]["type"] == "error"


def test_formula_if_is_lazy_and_does_not_evaluate_unselected_branch():
    sheet = Sheet(id="s", name="Calc")
    set_formula(sheet, "A1", '=IF(TRUE,7,WEBSERVICE("https://invalid.example"))')
    result = calculate_sheet(sheet)
    assert result["A1"] == {"type": "number", "value": 7}


def test_workbook_calculation_supports_quoted_cross_sheet_references_and_ranges():
    book = Workbook(sheets=[
        Sheet(id="assumptions", name="Assumptions", cells=[
            Cell("A1", value={"type": "number", "value": 20}),
            Cell("A2", value={"type": "number", "value": 22}),
        ]),
        Sheet(id="forecast", name="Forecast", cells=[
            Cell("B1", formula=Formula("='Assumptions'!A1*2")),
            Cell("B2", formula=Formula("=SUM('Assumptions'!A1:A2)")),
            Cell("B3", formula=Formula("=IF(B1>30,'Assumptions'!A2,0)")),
        ]),
    ])
    results = calculate_workbook(book)
    assert results["Forecast"]["B1"]["value"] == 40
    assert results["Forecast"]["B2"]["value"] == 42
    assert results["Forecast"]["B3"]["value"] == 22


def test_formula_iferror_lazily_uses_fallback_only_for_errors():
    sheet = Sheet(id="s", name="Calc")
    set_formula(sheet, "A1", "=IFERROR(10/0,25)")
    set_formula(sheet, "A2", '=IFERROR(5,WEBSERVICE("https://invalid.example"))')
    results = calculate_sheet(sheet)
    assert results["A1"] == {"type": "number", "value": 25}
    assert results["A2"] == {"type": "number", "value": 5}


def test_cell_mutations_preserve_existing_style_hyperlink_comment_and_extensions():
    sheet = Sheet(id="s", name="Styled", cells=[
        Cell("A1", value={"type": "string", "value": "before"}, style_id="7",
             hyperlink={"target": "https://example.com"},
             comment={"text": "keep", "author": "tester"},
             extensions={"vendor": {"key": "value"}})
    ])
    set_value(sheet, "A1", 12)
    cell = get_cell(sheet, "A1")
    assert cell.style_id == "7"
    assert cell.hyperlink["target"] == "https://example.com"
    assert cell.comment["text"] == "keep"
    assert cell.extensions["vendor"]["key"] == "value"
    set_formula(sheet, "A1", "=B1+1")
    cell = get_cell(sheet, "A1")
    assert cell.style_id == "7"
    assert cell.hyperlink["target"] == "https://example.com"
    assert cell.comment["text"] == "keep"
