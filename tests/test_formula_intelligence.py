from aijson import Cell, Formula, Sheet, Workbook, analyze_formula, formula_impact, translate_formula

def test_translation_respects_absolute_references_and_string_literals():
    assert translate_formula('=A1+$B$2+C$3+$D4+"A1"',rows=2,columns=1)=='=B3+$B$2+D$3+$D6+"A1"'

def test_translation_preserves_quoted_sheet_prefix():
    assert translate_formula("='Assumptions Data'!A1",rows=1,columns=1)=="='Assumptions Data'!B2"

def test_analysis_detects_volatile_and_external_references():
    report=analyze_formula("=IF(TODAY()>A1,[Book.xlsx]Sheet1!B2,0)")
    assert report["volatile"]==["TODAY"]
    assert report["external_references"]==["[Book.xlsx]"]

def test_impact_tracks_transitive_dependents():
    book=Workbook(sheets=[Sheet(id="s",name="Data",cells=[
        Cell("A1",value={"type":"number","value":2}),Cell("B1",formula=Formula("=A1+1")),Cell("C1",formula=Formula("=B1+1"))
    ])])
    assert formula_impact(book,["Data!A1"])["affected_formulas"]==["Data!B1","Data!C1"]

def test_named_range_dependencies_and_incremental_recalc_plan():
    book=Workbook(id="names",defined_names=[{"name":"InputValue","attr_text":"'Data'!$A$1"}],sheets=[
        Sheet(id="s",name="Data",cells=[
            Cell("A1",value={"type":"number","value":4}),
            Cell("B1",formula=Formula("=InputValue*3")),
            Cell("C1",formula=Formula("=B1+1")),
        ])
    ])
    impact=formula_impact(book,["Data!A1"])
    assert impact["affected_formulas"]==["Data!B1","Data!C1"]
    from aijson import plan_incremental_recalculation
    plan=plan_incremental_recalculation(book,["Data!A1"])
    assert plan["recalculate_in_order"]==["Data!B1","Data!C1"]

def test_structured_references_are_reported_separately():
    report=analyze_formula("=SUM(Sales[Net Amount])")
    assert report["structured_references"]==["Sales[Net Amount]"]


def test_named_formula_target_remains_in_incremental_dependency_order():
    book = Workbook(
        defined_names=[{"name": "CalculatedValue", "attr_text": "'Data'!$Z$1"}],
        sheets=[Sheet(id="s", name="Data", cells=[
            Cell("A1", formula=Formula("=CalculatedValue+1")),
            Cell("Y1", value={"type": "number", "value": 2}),
            Cell("Z1", formula=Formula("=Y1*3")),
        ])],
    )
    from aijson import plan_incremental_recalculation
    plan = plan_incremental_recalculation(book, ["Data!Y1"])
    assert plan["recalculate_in_order"] == ["Data!Z1", "Data!A1"]
