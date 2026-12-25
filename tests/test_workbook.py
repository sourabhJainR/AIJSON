import pytest

from aijson.workbook import Cell, ConversionIssue, ConversionReport, Formula, Sheet, Workbook


def sample_workbook():
    return Workbook(
        id="sales",
        title="Sales",
        sheets=[
            Sheet(
                id="sheet-1",
                name="Sales",
                cells=[
                    Cell("B2", formula=Formula("=SUM(B3:B8)", cached_value={"type": "number", "value": 42})),
                    Cell("A1", value={"type": "string", "value": "Product"}),
                    Cell("B1", value={"type": "string", "value": "Revenue"}),
                ],
                merges=["A10:B10"],
            ),
            Sheet(id="sheet-2", name="Notes", visibility="hidden"),
        ],
    )


def test_workbook_round_trip_preserves_sheets_formulas_and_sparse_cells():
    original = sample_workbook()
    restored = Workbook.from_dict(original.to_dict())
    assert restored.to_dict() == original.to_dict()
    assert [sheet.name for sheet in restored.sheets] == ["Sales", "Notes"]
    assert restored.sheets[0].cells[0].address == "A1"
    assert restored.sheets[0].cells[2].formula.expression == "=SUM(B3:B8)"
    assert restored.sheets[0].cells[2].formula.cached_value["value"] == 42


@pytest.mark.parametrize("address", ["A0", "XFE1", "A1048577", "not-a-cell", "A1:B2"])
def test_rejects_invalid_or_out_of_bounds_cell_addresses(address):
    with pytest.raises(ValueError):
        Cell(address, value={"type": "string", "value": "x"})


def test_rejects_duplicate_cells_and_sheet_names():
    with pytest.raises(ValueError, match="duplicate cell"):
        Sheet(id="s", name="Data", cells=[
            Cell("A1", value={"type": "number", "value": 1}),
            Cell("A1", value={"type": "number", "value": 2}),
        ])
    with pytest.raises(ValueError, match="unique"):
        Workbook(sheets=[Sheet(id="1", name="Data"), Sheet(id="2", name="data")])


def test_unknown_extensions_survive_round_trip():
    payload = sample_workbook().to_dict()
    payload["workbook"]["extensions"] = {"com.example.source": {"opaque": [1, 2, 3]}}
    restored = Workbook.from_dict(payload)
    assert restored.to_dict()["workbook"]["extensions"] == {
        "com.example.source": {"opaque": [1, 2, 3]}
    }


def test_conversion_report_marks_loss():
    report = ConversionReport("xlsx", "csv", preserved=["cell values"],
                              dropped=[ConversionIssue("FORMULA_DROPPED", "Formula cannot be represented")])
    assert report.lossless is False
    assert report.to_dict()["dropped"][0]["code"] == "FORMULA_DROPPED"


def test_unknown_fields_at_every_model_level_are_preserved():
    payload = sample_workbook().to_dict()
    payload["future_root"] = {"v": 1}
    payload["workbook"]["future_workbook"] = "keep"
    payload["workbook"]["sheets"][0]["future_sheet"] = [1, 2]
    formula_cell = next(cell for cell in payload["workbook"]["sheets"][0]["cells"]
                        if "formula" in cell)
    formula_cell["future_cell"] = True
    formula_cell["formula"]["future_formula"] = "x"
    restored = Workbook.from_dict(payload).to_dict()
    assert restored["workbook"]["extensions"]["org.aijson.unknown_fields"]["future_workbook"] == "keep"
    assert restored["workbook"]["extensions"]["org.aijson.unknown_root"]["future_root"] == {"v": 1}
    sheet = restored["workbook"]["sheets"][0]
    assert sheet["extensions"]["org.aijson.unknown_fields"]["future_sheet"] == [1, 2]
    cell = next(item for item in sheet["cells"] if "formula" in item)
    assert cell["extensions"]["org.aijson.unknown_fields"]["future_cell"] is True
    assert cell["formula"]["extensions"]["org.aijson.unknown_fields"]["future_formula"] == "x"
