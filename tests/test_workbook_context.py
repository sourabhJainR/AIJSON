from aijson import (
    Cell, Formula, Sheet, Workbook, build_formula_graph, render_workbook_context,
)


def sample():
    return Workbook(sheets=[
        Sheet(
            id="s1", name="Forecast",
            cells=[
                Cell("A1", value={"type": "string", "value": "Revenue"}),
                Cell("A2", value={"type": "number", "value": 10}),
                Cell("B2", formula=Formula("=A2*2")),
                Cell("B3", formula=Formula("='Assumptions'!$A$1+SUM(A2:A3)&\"C9\"")),
                Cell("C2", value={"type": "number", "value": 20}),
            ],
            dimensions={
                "row_dimensions": {"3": {"hidden": True}},
                "column_dimensions": {"C": {"hidden": True}},
                "freeze_panes": "A2",
            },
            merges=["D1:E1"],
        ),
        Sheet(
            id="s2", name="Assumptions", visibility="hidden",
            cells=[
                Cell("A1", value={"type": "number", "value": 5}),
                Cell("A2", formula=Formula("=A3")),
                Cell("A3", formula=Formula("=A2")),
            ],
        ),
    ])


def test_formula_graph_resolves_local_cross_sheet_ranges_and_string_literals():
    graph = build_formula_graph(sample())
    assert graph["dependencies"]["Forecast!B2"] == ["Forecast!A2"]
    assert graph["dependencies"]["Forecast!B3"] == [
        "Assumptions!A1", "Forecast!A2", "Forecast!A3"
    ]
    assert "Forecast!C9" not in graph["dependencies"]["Forecast!B3"]
    assert graph["dependents"]["Forecast!A2"] == ["Forecast!B2", "Forecast!B3"]
    assert graph["cycles"] == [["Assumptions!A2", "Assumptions!A3", "Assumptions!A2"]]


def test_formula_graph_keeps_oversized_ranges_compact():
    book = Workbook(sheets=[
        Sheet(id="s", name="Data", cells=[Cell("A1", formula=Formula("=SUM(A1:XFD1048576)"))])
    ])
    graph = build_formula_graph(book, max_range_cells=100)
    assert graph["dependencies"]["Data!A1"] == ["Data!A1:XFD1048576"]
    assert graph["unexpanded_ranges"] == [
        {"formula": "Data!A1", "range": "Data!A1:XFD1048576"}
    ]


def test_context_defaults_to_all_data_and_describes_hidden_layout():
    book = sample()
    context, report = render_workbook_context(book)
    forecast = context["workbook"]["sheets"][0]
    assert [cell["a"] for cell in forecast["cells"]] == ["A1", "A2", "B2", "B3", "C2"]
    assert forecast["layout"]["hidden_rows"] == [3]
    assert forecast["layout"]["hidden_columns"] == [3]
    assert report["cells_included"] == 8
    assert report["truncated"] is False


def test_visible_context_excludes_hidden_cells_without_mutating_workbook():
    book = sample()
    context, _ = render_workbook_context(book, visibility="visible")
    forecast = context["workbook"]["sheets"][0]
    assert [cell["a"] for cell in forecast["cells"]] == ["A1", "A2", "B2"]
    assert len(book.sheets[0].cells) == 5


def test_context_supports_sheet_range_and_token_budget():
    book = sample()
    context, report = render_workbook_context(
        book, sheets=["Forecast"], ranges={"Forecast": "A1:B3"},
        max_tokens=1500, tokenizer=lambda text: len(text),
    )
    assert len(context["workbook"]["sheets"]) == 1
    assert all(cell["a"] in {"A1", "A2", "B2", "B3"}
               for cell in context["workbook"]["sheets"][0]["cells"])
    assert report["tokenizer"] == "custom"
    assert report["tokens"] <= 1500

import pytest

def test_fixed_metadata_overflow_is_rejected():
    book = Workbook(sheets=[Sheet(id="s", name="Data")])
    with pytest.raises(ValueError, match="fixed workbook metadata"):
        render_workbook_context(book, max_tokens=1, tokenizer=lambda text: len(text))
