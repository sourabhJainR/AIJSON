from benchmarks.workbook_benchmark import run

def test_benchmark_reports_fidelity_and_sizes():
    result=run(rows=5,columns=3)
    assert result["input"]["cells"]==30
    assert result["measurements"]["compact_ai_context"]["bytes"]>0
    assert result["measurements"]["aijson_workbook"]["fidelity"] is True
