from aijson import Cell, Formula, Sheet, Workbook, calculate_workbook, formula_impact
from aijson.formula_intelligence import analyze_formula
from aijson.workbook_ops import set_value


def build_table_workbook():
    data = Sheet(id="data", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "Region"}),
        Cell("B1", value={"type": "string", "value": "Revenue"}),
        Cell("C1", value={"type": "string", "value": "Tax"}),
        Cell("A2", value={"type": "string", "value": "West"}),
        Cell("B2", value={"type": "number", "value": 100}),
        Cell("C2", formula=Formula("=[@Revenue]*0.1")),
        Cell("A3", value={"type": "string", "value": "East"}),
        Cell("B3", value={"type": "number", "value": 250}),
        Cell("C3", formula=Formula("=[@Revenue]*0.1")),
    ], tables=[{
        "name": "RevenueTable", "display_name": "RevenueTable", "ref": "A1:C3",
        "header_row_count": 1, "totals_row_count": 0,
        "columns": [{"name": "Region"}, {"name": "Revenue"}, {"name": "Tax"}],
    }])
    summary = Sheet(id="summary", name="Summary", cells=[
        Cell("A1", formula=Formula("=SUM(RevenueTable[Revenue])")),
        Cell("A2", formula=Formula("=SUM(RevenueTable[[#Data],[Tax]])")),
        Cell("A3", formula=Formula('=VLOOKUP("East",RevenueTable[[#All],[Region]],1,FALSE)')),
    ])
    return Workbook(sheets=[data, summary])


def test_structured_table_references_and_current_row_calculation():
    workbook = build_table_workbook()
    results = calculate_workbook(workbook)
    assert results["Data"]["C2"]["value"] == 10
    assert results["Data"]["C3"]["value"] == 25
    assert results["Summary"]["A1"]["value"] == 350
    assert results["Summary"]["A2"]["value"] == 35
    assert results["Summary"]["A3"]["value"] == "East"


def test_structured_references_are_in_formula_analysis_and_dependencies():
    workbook = build_table_workbook()
    analysis = analyze_formula("=SUM(RevenueTable[Revenue])")
    assert analysis["structured_references"]
    impact = formula_impact(workbook, ["Data!B2"])
    assert "Summary!A1" in impact["affected_formulas"]
