from __future__ import annotations

import pytest
from openpyxl import Workbook as OpenpyxlWorkbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.workbook.defined_name import DefinedName

from aijson import read_workbook_xlsx, write_workbook_xlsx


def build_presentation_book(path):
    book = OpenpyxlWorkbook()
    ws = book.active
    ws.title = "Quarterly"
    ws.append(["Region", "Revenue"])
    ws.append(["West", 100])
    ws.append(["East", 250])
    ws["A2"].font = Font(bold=True, italic=True, color="FF0000")
    ws["B2"].fill = PatternFill("solid", fgColor="FFFF00")
    ws["B2"].number_format = '$#,##0.00'
    ws["A3"].hyperlink = "https://example.com"
    ws["A3"].comment = Comment("Reviewed", "AIJSON")
    ws.conditional_formatting.add(
        "B2:B3", FormulaRule(formula=["B2>150"], font=Font(color="FF00FF"))
    )
    table = Table(displayName="RevenueTable", ref="A1:B3")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2",
        showFirstColumn=False, showLastColumn=False, showRowStripes=True,
        showColumnStripes=False)
    ws.add_table(table)
    ws.protection.sheet = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_margins.left = 0.25
    ws.print_options.horizontalCentered = True
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.row_dimensions[2].height = 24
    ws.column_dimensions["A"].width = 28
    ws.print_area = "A1:B3"
    ws.sheet_view.showGridLines = False
    book.defined_names.add(DefinedName("RevenueTarget", attr_text="250"))
    ws.defined_names.add(DefinedName("LocalTarget", attr_text="200"))
    chart = BarChart()
    chart.title = "Revenue by Region"
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=3))
    ws.add_chart(chart, "D2")
    book.save(path)


def test_xlsx_round_trips_presentation_and_chart_definitions(tmp_path):
    source, output = tmp_path / "presentation.xlsx", tmp_path / "roundtrip.xlsx"
    build_presentation_book(source)
    model, report = read_workbook_xlsx(source, preserve_package=False)
    sheet = model.sheets[0]
    assert sheet.conditional_formats
    assert sheet.protection["sheet"] is True
    assert sheet.print_settings["page_setup"]["orientation"] == "landscape"
    assert sheet.print_settings["page_margins"]["left"] == 0.25
    assert sheet.tables[0]["table_xml"]
    assert sheet.drawings[0]["kind"] == "chart"
    assert model.defined_names
    assert model.style_components["fonts"]

    write_workbook_xlsx(model, output, strict=True)
    result = load_workbook(output, data_only=False)
    ws = result["Quarterly"]
    assert ws["A2"].font.bold and ws["A2"].font.italic
    assert ws["B2"].number_format == '$#,##0.00'
    assert len(ws.conditional_formatting) == 1
    assert ws.protection.sheet is True
    assert ws.page_setup.orientation == "landscape"
    assert ws.page_margins.left == 0.25
    assert ws.print_options.horizontalCentered is True
    assert ws.row_dimensions[2].height == 24
    assert ws.column_dimensions["A"].width == 28
    assert "$A$1:$B$3" in str(ws.print_area)
    assert ws.sheet_view.showGridLines is False
    assert "RevenueTable" in ws.tables
    assert len(ws._charts) == 1
    assert "RevenueTarget" in result.defined_names
    assert "LocalTarget" in ws.defined_names


def test_rich_text_runs_are_retained_when_supported_by_openpyxl(tmp_path):
    rich_text = pytest.importorskip("openpyxl.cell.rich_text")
    from openpyxl.cell.text import InlineFont

    source, output = tmp_path / "rich.xlsx", tmp_path / "rich-out.xlsx"
    book = OpenpyxlWorkbook()
    cell = book.active["A1"]
    cell.value = rich_text.CellRichText(
        rich_text.TextBlock(InlineFont(b=True, color="FFFF0000"), "Important"),
        " note",
    )
    book.save(source)
    model, _ = read_workbook_xlsx(source, preserve_package=False)
    assert model.sheets[0].cells[0].rich_text
    write_workbook_xlsx(model, output, strict=True)
    loaded = load_workbook(output, rich_text=True)
    assert str(loaded.active["A1"].value) == "Important note"
    assert loaded.active["A1"].value[0].font.b is True


def test_xlsx_opaque_package_roundtrip_remains_byte_identical(tmp_path):
    source, output = tmp_path / "opaque.xlsx", tmp_path / "opaque-copy.xlsx"
    book = OpenpyxlWorkbook()
    book.active["A1"] = "unchanged"
    book.save(source)
    model, _ = read_workbook_xlsx(source, preserve_package=True)
    write_workbook_xlsx(model, output)
    assert source.read_bytes() == output.read_bytes()



def test_xlsx_round_trips_embedded_image_bytes_and_anchor(tmp_path):
    pil = pytest.importorskip("PIL.Image")
    from openpyxl.drawing.image import Image as SpreadsheetImage

    source, output = tmp_path / "image.xlsx", tmp_path / "image-out.xlsx"
    picture = tmp_path / "pixel.png"
    pil.new("RGB", (3, 2), "red").save(picture)
    book = OpenpyxlWorkbook()
    book.active["A1"] = "image"
    book.active.add_image(SpreadsheetImage(picture), "C3")
    book.save(source)

    model, _ = read_workbook_xlsx(source, preserve_package=False)
    drawing = model.sheets[0].drawings[0]
    assert drawing["kind"] == "image"
    assert drawing["width"] == 3 and drawing["height"] == 2
    write_workbook_xlsx(model, output, strict=True)
    loaded = load_workbook(output)
    assert len(loaded.active._images) == 1
    assert loaded.active._images[0].width == 3
    assert loaded.active._images[0].height == 2


def test_edited_xlsx_reports_each_unsupported_opaque_part_and_strict_blocks(tmp_path):
    import zipfile
    from aijson import set_value

    source, output = tmp_path / "opaque-pivot.xlsx", tmp_path / "edited-pivot.xlsx"
    book = OpenpyxlWorkbook()
    book.active["A1"] = 1
    book.save(source)
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("xl/pivotCache/pivotCacheDefinition1.xml", "<pivotCacheDefinition/>")
    model, _ = read_workbook_xlsx(source, preserve_package=True)
    set_value(model.sheets[0], "A1", 2)
    with pytest.raises(ValueError, match="pivotCacheDefinition1.xml"):
        write_workbook_xlsx(model, output, strict=True)
    report = write_workbook_xlsx(model, output, strict=False)
    assert any(issue.path == "xl/pivotCache/pivotCacheDefinition1.xml"
               for issue in report.unsupported)
