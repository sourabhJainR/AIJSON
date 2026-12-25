from aijson import Cell, Formula, Sheet, Workbook, calculate_sheet, calculate_workbook
from aijson.formula_functions import FUNCTION_REGISTRY
from aijson.workbook_ops import set_formula, set_value


def test_formula_function_registry_and_math_text_lookup_statistics():
    sheet = Sheet(id="s", name="Data")
    set_value(sheet, "A1", "West")
    set_value(sheet, "B1", 100)
    set_value(sheet, "A2", "East")
    set_value(sheet, "B2", 250)
    set_value(sheet, "A3", "North")
    set_value(sheet, "B3", 150)
    set_formula(sheet, "D1", "=SUM(B1:B3)")
    set_formula(sheet, "D2", "=AVERAGE(B1:B3)")
    set_formula(sheet, "D3", '=COUNTIF(B1:B3,">100")')
    set_formula(sheet, "D4", '=VLOOKUP("East",A1:B3,2,FALSE)')
    set_formula(sheet, "D5", "=INDEX(A1:B3,2,2)")
    set_formula(sheet, "D6", '=MATCH("North",A1:A3,0)')
    set_formula(sheet, "D7", '=TEXTJOIN("-",TRUE,A1:A3)')
    set_formula(sheet, "D8", "=MEDIAN(B1:B3)")
    results = calculate_sheet(sheet)
    assert results["D1"]["value"] == 500
    assert results["D2"]["value"] == 500 / 3
    assert results["D3"]["value"] == 2
    assert results["D4"]["value"] == 250
    assert results["D5"]["value"] == 250
    assert results["D6"]["value"] == 3
    assert results["D7"]["value"] == "West-East-North"
    assert results["D8"]["value"] == 150
    assert FUNCTION_REGISTRY["VLOOKUP"]["group"] == "lookup_reference"


def test_formula_date_functions_return_typed_dates():
    sheet = Sheet(id="s", name="Dates")
    set_formula(sheet, "A1", "=DATE(2026,12,25)")
    set_formula(sheet, "A2", "=EOMONTH(A1,1)")
    results = calculate_sheet(sheet)
    assert results["A1"] == {"type": "date", "value": "2026-12-25"}
    assert results["A2"] == {"type": "date", "value": "2027-01-31"}


def test_workbook_calculation_resolves_global_local_and_range_names():
    workbook = Workbook(
        sheets=[
            Sheet(id="a", name="Assumptions", cells=[
                Cell("A1", value={"type": "number", "value": 20}),
                Cell("A2", value={"type": "number", "value": 22}),
            ]),
            Sheet(id="f", name="Forecast", cells=[
                Cell("A1", formula=Formula("=B1*TaxRate")),
                Cell("A2", formula=Formula("=SUM(SalesRange)")),
                Cell("A3", formula=Formula("=LocalBudget+1")),
                Cell("A4", formula=Formula("=SUM('Assumptions'!$A$1:$A$2)")),
                Cell("A5", formula=Formula("=SUM(NestedRange)")),
            ]),
        ],
        defined_names=[
            {"name": "TaxRate", "attr_text": "0.15"},
            {"name": "SalesRange", "attr_text": "'Assumptions'!$A$1:$A$2"},
            {"name": "NestedRange", "attr_text": "SalesRange"},
            {"name": "LocalBudget", "attr_text": "50", "local_sheet_id": 1},
        ],
    )
    set_value(workbook.sheets[1], "B1", 200)
    results = calculate_workbook(workbook)
    assert results["Forecast"]["A1"]["value"] == 30
    assert results["Forecast"]["A2"]["value"] == 42
    assert results["Forecast"]["A3"]["value"] == 51
    assert results["Forecast"]["A4"]["value"] == 42
    assert results["Forecast"]["A5"]["value"] == 42


def test_formula_calculation_limits_reject_unbounded_work():
    import pytest
    sheet = Sheet(id="s", name="Limits")
    set_formula(sheet, "A1", "=SUM(A1:A100)")
    with pytest.raises(ValueError, match="formula count"):
        calculate_sheet(sheet, max_formulas=0)
    assert calculate_sheet(sheet, max_range_cells=10)["A1"]["type"] == "error"


def test_formula_error_predicates_and_ifna_are_lazy():
    sheet = Sheet(id="s", name="Errors")
    set_formula(sheet, "A1", "=ISERROR(1/0)")
    set_formula(sheet, "A2", "=ISERR(NA())")
    set_formula(sheet, "A3", "=ISNA(NA())")
    set_formula(sheet, "A4", "=IFNA(NA(),42)")
    set_formula(sheet, "A5", "=IFNA(7,WEBSERVICE(\"https://invalid.example\"))")
    results = calculate_sheet(sheet)
    assert results["A1"]["value"] is True
    assert results["A2"]["value"] is False
    assert results["A3"]["value"] is True
    assert results["A4"]["value"] == 42
    assert results["A5"]["value"] == 7


def test_formula_copy_fill_handles_quoted_sheets_and_mixed_absolute_refs():
    from aijson import translate_formula

    assert translate_formula("='Sales Data'!$A1+B$2+$C$3", rows=1, columns=2) == (
        "='Sales Data'!$A2+D$2+$C$3"
    )


def test_defined_name_dependencies_flow_into_impact_and_recalc_plan():
    from aijson import formula_impact, plan_incremental_recalculation

    workbook = Workbook(
        sheets=[
            Sheet(id="d", name="Data", cells=[
                Cell("A1", value={"type": "number", "value": 10}),
                Cell("A2", value={"type": "number", "value": 20}),
                Cell("A3", value={"type": "number", "value": 30}),
            ]),
            Sheet(id="s", name="Summary", cells=[
                Cell("A1", formula=Formula("=SUM(SalesRange)")),
                Cell("A2", formula=Formula("=A1*2")),
            ]),
        ],
        defined_names=[{"name": "SalesRange", "attr_text": "'Data'!$A$1:$A$3"}],
    )
    impact = formula_impact(workbook, ["Data!A2"])
    assert impact["affected_formulas"] == ["Summary!A1", "Summary!A2"]
    plan = plan_incremental_recalculation(workbook, ["Data!A2"])
    assert plan["recalculate_in_order"] == ["Summary!A1", "Summary!A2"]


def test_formula_ifs_switch_choose_and_xlookup():
    sheet = Sheet(id="s", name="Functions")
    set_value(sheet, "A1", "A")
    set_value(sheet, "A2", "B")
    set_value(sheet, "A3", "C")
    set_value(sheet, "B1", 10)
    set_value(sheet, "B2", 20)
    set_value(sheet, "B3", 30)
    set_formula(sheet, "D1", '=IFS(B1>20,"high",B1>5,"mid",TRUE,"low")')
    set_formula(sheet, "D2", '=SWITCH(A2,"A",1,"B",2,0)')
    set_formula(sheet, "D3", '=CHOOSE(2,"first","second","third")')
    set_formula(sheet, "D4", '=XLOOKUP("B",A1:A3,B1:B3)')
    set_formula(sheet, "D5", '=XLOOKUP("Z",A1:A3,B1:B3,"missing")')
    results = calculate_sheet(sheet)
    assert results["D1"]["value"] == "mid"
    assert results["D2"]["value"] == 2
    assert results["D3"]["value"] == "second"
    assert results["D4"]["value"] == 20
    assert results["D5"]["value"] == "missing"


def test_formula_xlookup_wildcard_and_approximate_match():
    sheet = Sheet(id="s", name="Lookup")
    set_value(sheet, "A1", "Apple")
    set_value(sheet, "A2", "Apricot")
    set_value(sheet, "A3", "Banana")
    set_value(sheet, "B1", 1)
    set_value(sheet, "B2", 2)
    set_value(sheet, "B3", 3)
    set_formula(sheet, "D1", '=XLOOKUP("Ap*",A1:A3,B1:B3,"none",2)')
    set_formula(sheet, "D2", '=XLOOKUP("Aardvark",A1:A3,B1:B3,"none",-1)')
    results = calculate_sheet(sheet)
    assert results["D1"]["value"] == 1
    assert results["D2"]["value"] == "none"


def test_lazy_error_handlers_recover_nested_function_argument_errors():
    sheet = Sheet(id="s", name="NestedErrors")
    set_formula(sheet, "A1", "=IFERROR(SUM(1/0,2),25)")
    set_formula(sheet, "A2", "=ISERROR(SUM(1/0,2))")
    results = calculate_sheet(sheet)
    assert results["A1"]["value"] == 25
    assert results["A2"]["value"] is True


def test_multi_criteria_aggregate_functions():
    sheet = Sheet(id="s", name="Criteria")
    for address, value in [("A1", "West"), ("A2", "West"), ("A3", "East"),
                           ("B1", "Open"), ("B2", "Closed"), ("B3", "Open"),
                           ("C1", 10), ("C2", 20), ("C3", 30)]:
        set_value(sheet, address, value)
    set_formula(sheet, "E1", '=COUNTIFS(A1:A3,"West",B1:B3,"Open")')
    set_formula(sheet, "E2", '=SUMIFS(C1:C3,A1:A3,"West",B1:B3,"Closed")')
    set_formula(sheet, "E3", '=AVERAGEIFS(C1:C3,A1:A3,"West")')
    results = calculate_sheet(sheet)
    assert results["E1"]["value"] == 1
    assert results["E2"]["value"] == 20
    assert results["E3"]["value"] == 15


def test_formula_percent_operator_and_unary_power_precedence():
    sheet = Sheet(id="s", name="Operators")
    set_formula(sheet, "A1", "=200*10%")
    set_formula(sheet, "A2", "=-2^2")
    set_formula(sheet, "A3", "=2^-2")
    results = calculate_sheet(sheet)
    assert results["A1"]["value"] == 20
    assert results["A2"]["value"] == -4
    assert results["A3"]["value"] == 0.25


def test_formula_analysis_recognizes_a_trailing_defined_name():
    from aijson.formula_intelligence import analyze_formula
    analysis = analyze_formula("=SalesRange", {"SalesRange": "'Data'!$A$1:$A$3"})
    assert analysis["named_references"][0]["name"] == "SalesRange"
