"""Reproducible representation benchmark: python -m benchmarks.workbook_benchmark."""
import argparse, json, platform, time
from pathlib import Path
from aijson import Cell, Formula, Sheet, Workbook, Document, Record, render_workbook_context, to_ndjson, to_toon

def generate(rows=1000,columns=12):
    sheets=[]
    for si,name in enumerate(("Actuals","Forecast")):
        cells=[]
        for r in range(1,rows+1):
            for c in range(1,columns+1):
                n=c; col=""
                while n:n,rem=divmod(n-1,26);col=chr(65+rem)+col
                addr=f"{col}{r}"
                if r==1:cells.append(Cell(addr,value={"type":"string","value":f"field_{c}"}))
                elif c==columns and r>2:cells.append(Cell(addr,formula=Formula(f"={col}{r-1}+1")))
                else:cells.append(Cell(addr,value={"type":"number","value":(r*c+si)%997}))
        sheets.append(Sheet(id=f"s{si}",name=name,cells=cells,dimensions={"row_dimensions":{"5":{"hidden":True}},"column_dimensions":{"B":{"hidden":True}}}))
    return Workbook(id="benchmark",title="Synthetic workbook",sheets=sheets)

def _records(book):
    sheet=book.sheets[0]; rows={}
    import re
    for cell in sheet.cells:
        m=re.fullmatch(r"([A-Z]+)([1-9][0-9]*)",cell.address); col=0
        for ch in m.group(1):col=col*26+ord(ch)-64
        row=int(m.group(2))
        if row==1:continue
        value=cell.formula.expression if cell.formula else (cell.value or {}).get("value")
        rows.setdefault(row,{})[f"c{col}"]=value
    return Document(records=[Record(data,id=str(row)) for row,data in sorted(rows.items())])

def _tokens(payload,model):
    try:
        import tiktoken
        enc=tiktoken.encoding_for_model(model) if model else tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(payload)),f"tiktoken:{enc.name}"
    except (ImportError,KeyError):return (len(payload.encode())+3)//4,"bytes_div_4_estimate"

def run(rows=1000,columns=12,model=None):
    book=generate(rows,columns); context,ctx_report=render_workbook_context(book)
    records=_records(book)
    candidates={
      "canonical_workbook":json.dumps(book.to_dict(),separators=(",",":"),ensure_ascii=False),
      "compact_ai_context":json.dumps(context,separators=(",",":"),ensure_ascii=False),
      "flat_json_records":json.dumps([r.data for r in records.records],separators=(",",":"),ensure_ascii=False),
      "ndjson_records":to_ndjson(records),
    }
    try:candidates["toon_records"]=to_toon(records)
    except ImportError:pass
    measurements={}
    for name,payload in candidates.items():
        start=time.perf_counter();decoded=json.loads(payload) if name!="ndjson_records" and name!="toon_records" else None
        if name=="ndjson_records":decoded=[json.loads(line) for line in payload.splitlines() if line.strip()]
        elapsed=(time.perf_counter()-start)*1000; tokens,method=_tokens(payload,model)
        measurements[name]={"bytes":len(payload.encode()),"tokens":tokens,"tokenizer":method,
          "parse_ms":round(elapsed,3),"fidelity":"not_applicable" if name=="toon_records" else "parsed"}
    return {"benchmark":"aijson-workbook-representation-v1",
      "environment":{"python":platform.python_version(),"platform":platform.platform()},
      "input":{"rows":rows,"columns":columns,"sheets":2,"cells":sum(len(s.cells) for s in book.sheets)},
      "context_report":ctx_report,"measurements":measurements,
      "task_suite":{"path":"benchmarks/workbook_tasks.json","purpose":"labelled semantic tasks; requires explicit model/provider runs"},
      "notes":["Tokenizer counts are specific to the selected encoding; fallback is an estimate.",
       "TOON is optional and represents flat record data only, not workbook layout/formulas.",
       "This measures serialization and parsing, not model answer quality."]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--rows",type=int,default=1000);p.add_argument("--columns",type=int,default=12);p.add_argument("--model");p.add_argument("--output")
    a=p.parse_args()
    if a.rows<2 or a.columns<1:p.error("rows must be >=2 and columns >=1")
    out=json.dumps(run(a.rows,a.columns,a.model),indent=2)
    if a.output:Path(a.output).write_text(out+"\n",encoding="utf-8")
    else:print(out)
if __name__=="__main__":main()
