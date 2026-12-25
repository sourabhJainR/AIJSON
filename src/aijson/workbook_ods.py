"""Bounded ODS scalar-cell adapter. Advanced ODF features are reported as unsupported."""
from pathlib import Path
from .workbook import Cell, ConversionIssue, ConversionReport, Sheet, Workbook

def _imports():
    try:
        from odf.opendocument import load, OpenDocumentSpreadsheet
        from odf.table import Table, TableRow, TableCell
        from odf.text import P
        from odf.teletype import extractText
        return load,OpenDocumentSpreadsheet,Table,TableRow,TableCell,P,extractText
    except ImportError as exc: raise ImportError("ODS support requires pip install aijson[ods]") from exc

def from_ods(source,*,max_cells=5_000_000):
    load,_,Table,Row,CellNode,P,extractText=_imports(); doc=load(str(source)); sheets=[]; report=ConversionReport("ods","aijson-workbook")
    for si,table in enumerate(doc.spreadsheet.getElementsByType(Table)):
        cells=[]; r=0
        for row in table.getElementsByType(Row):
            r+=1; c=0
            for node in row.getElementsByType(CellNode):
                repeat=max(1,int(node.getAttribute("numbercolumnsrepeated") or 1)); typ=node.getAttribute("valuetype")
                if typ=="string": val={"type":"string","value":"\n".join(extractText(x) for x in node.getElementsByType(P))}
                elif typ in {"float","currency","percentage"}: val={"type":"number","value":float(node.getAttribute("value") or 0)}
                elif typ=="boolean": val={"type":"boolean","value":node.getAttribute("booleanvalue")=="true"}
                elif typ=="date": val={"type":"datetime","value":node.getAttribute("datevalue")}
                else: val=None
                if val:
                    for offset in range(repeat):
                        col=c+offset+1; n=col; letters=""
                        while n:n,rem=divmod(n-1,26);letters=chr(65+rem)+letters
                        cells.append(Cell(f"{letters}{r}",value=val))
                        if len(cells)>max_cells: raise ValueError("ODS worksheet exceeds cell limit")
                c+=repeat
        sheets.append(Sheet(id=f"sheet-{si+1}",name=(table.getAttribute("name") or f"Sheet{si+1}")[:31],cells=cells))
    report.preserved.extend(["worksheet names","typed scalar values"])
    report.unsupported.append(ConversionIssue("ODS_FEATURES_PARTIAL","Styles, formulas, merged ranges, charts, validations and advanced layout are not fully mapped.",source_feature="ODS advanced features"))
    return Workbook(sheets=sheets,title=Path(source).stem),report

def to_ods(workbook,target):
    _,Create,Table,Row,CellNode,P,_=_imports(); doc=Create(); report=ConversionReport("aijson-workbook","ods")
    for sheet in workbook.sheets:
        table=Table(name=sheet.name[:31]); coords={}; maxr=maxc=0
        for cell in sheet.cells:
            import re
            m=re.fullmatch(r"([A-Z]+)([1-9][0-9]*)",cell.address); col=0
            for ch in m.group(1):col=col*26+ord(ch)-64
            row=int(m.group(2));coords[row,col]=cell;maxr=max(maxr,row);maxc=max(maxc,col)
        for r in range(1,maxr+1):
            row=Row()
            for c in range(1,maxc+1):
                cell=coords.get((r,c)); node=CellNode()
                if cell and cell.formula: node.setAttribute("formula",cell.formula.expression)
                elif cell and cell.value:
                    kind,val=cell.value.get("type"),cell.value.get("value")
                    if kind=="number":node.setAttribute("valuetype","float");node.setAttribute("value",str(val))
                    elif kind=="boolean":node.setAttribute("valuetype","boolean");node.setAttribute("booleanvalue","true" if val else "false")
                    elif kind=="string":node.setAttribute("valuetype","string");node.addElement(P(text=str(val)))
                row.addElement(node)
            table.addElement(row)
        doc.spreadsheet.addElement(table)
    doc.save(str(target)); report.preserved.append("worksheet names and scalar values")
    report.unsupported.append(ConversionIssue("ODS_LAYOUT_PARTIAL","Styles, hidden dimensions, merges, charts and validations are not exported.",source_feature="ODS presentation features"))
    return report
