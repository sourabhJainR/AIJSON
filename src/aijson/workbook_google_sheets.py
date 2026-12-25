"""Pure Google Sheets v4 resource JSON mapping; no OAuth or network operations."""
import re
from .workbook import Cell, ConversionIssue, ConversionReport, Formula, Sheet, Workbook

def _col(n):
    out=""
    while n:n,r=divmod(n-1,26);out=chr(65+r)+out
    return out

def from_google_sheets(resource):
    if not isinstance(resource,dict) or not isinstance(resource.get("sheets"),list):raise ValueError("Google Sheets resource requires sheets[]")
    sheets=[]; report=ConversionReport("google-sheets-v4","aijson-workbook")
    for i,item in enumerate(resource["sheets"]):
        props=item.get("properties",{}); data=(item.get("data") or [{}])[0]; cells=[]
        for r,row in enumerate(data.get("rowData",[]),1):
            for c,entry in enumerate(row.get("values",[]),1):
                v=entry.get("userEnteredValue") or entry.get("effectiveValue") or {}
                if "formulaValue" in v: cell=Cell(f"{_col(c)}{r}",formula=Formula("="+v["formulaValue"].lstrip("=")))
                elif "numberValue" in v: cell=Cell(f"{_col(c)}{r}",value={"type":"number","value":v["numberValue"]})
                elif "boolValue" in v: cell=Cell(f"{_col(c)}{r}",value={"type":"boolean","value":v["boolValue"]})
                elif "stringValue" in v: cell=Cell(f"{_col(c)}{r}",value={"type":"string","value":v["stringValue"]})
                else: continue
                cells.append(cell)
        gp=props.get("gridProperties",{})
        sheets.append(Sheet(id=str(props.get("sheetId",i+1)),name=(props.get("title") or f"Sheet{i+1}")[:31],cells=cells,
            visibility="hidden" if props.get("hidden") else "visible",
            dimensions={k:v for k,v in {"row_count":gp.get("rowCount"),"column_count":gp.get("columnCount"),
                "frozen_row_count":gp.get("frozenRowCount"),"frozen_column_count":gp.get("frozenColumnCount"),
                "hide_gridlines":gp.get("hideGridlines")}.items() if v is not None}))
    props=resource.get("properties",{})
    book=Workbook(id=resource.get("spreadsheetId"),title=props.get("title"),locale=props.get("locale"),sheets=sheets,
        extensions={"org.google.sheets":{"spreadsheet_url":resource.get("spreadsheetUrl"),"time_zone":props.get("timeZone")}})
    report.preserved.extend(["spreadsheet identity","sheet names","scalar values","formula expressions","basic grid properties"])
    report.unsupported.append(ConversionIssue("GOOGLE_SHEETS_FEATURES_PARTIAL","Formatting, rich text, protections, filters, charts, pivots and named ranges require additional mapping.",source_feature="Google Sheets extended resource"))
    return book,report

def to_google_sheets(workbook):
    report=ConversionReport("aijson-workbook","google-sheets-v4"); sheets=[]
    for i,sheet in enumerate(workbook.sheets):
        props={"sheetId":int(sheet.id) if sheet.id.isdigit() else i+1,"title":sheet.name,"index":i,
               "hidden":sheet.visibility!="visible"}
        dims=sheet.dimensions; props["gridProperties"]={out_key:dims[in_key] for in_key,out_key in (("row_count","rowCount"),("column_count","columnCount"),("frozen_row_count","frozenRowCount"),("frozen_column_count","frozenColumnCount"),("hide_gridlines","hideGridlines")) if in_key in dims}
        rows={}
        for cell in sheet.cells:
            m=re.fullmatch(r"([A-Z]+)([1-9][0-9]*)",cell.address); col=0
            for ch in m.group(1):col=col*26+ord(ch)-64
            r=int(m.group(2))
            if cell.formula:v={"formulaValue":cell.formula.expression.lstrip("=")}
            elif cell.value:
                kind,val=cell.value.get("type"),cell.value.get("value"); key={"number":"numberValue","boolean":"boolValue","string":"stringValue"}.get(kind)
                if not key:report.unsupported.append(ConversionIssue("CELL_TYPE_NOT_MAPPED",f"Cell type {kind!r} not mapped.",path=f"{sheet.name}!{cell.address}"));continue
                v={key:val}
            else:continue
            rows.setdefault(r,{})[col]={"userEnteredValue":v}
        data=[]
        for r in range(1,max(rows,default=0)+1):
            values=rows.get(r,{}); data.append({"values":[values.get(c,{}) for c in range(1,max(values,default=0)+1)]})
        sheets.append({"properties":props,"data":[{"rowData":data}]})
    resource={"properties":{"title":workbook.title or "AIJSON workbook","locale":workbook.locale or "en_US"},"sheets":sheets}
    if workbook.id:resource["spreadsheetId"]=workbook.id
    report.preserved.extend(["sheet names","scalar values","formula expressions"])
    report.unsupported.append(ConversionIssue("GOOGLE_SHEETS_TRANSPORT_EXTERNAL","This is a resource payload only; it does not authenticate, upload or create a remote spreadsheet.",source_feature="Google Sheets API transport"))
    return resource,report
