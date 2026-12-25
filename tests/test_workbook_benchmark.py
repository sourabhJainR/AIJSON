from pathlib import Path
import runpy

def test_benchmark_reports_fidelity_and_sizes():
    namespace = runpy.run_path(str(Path(__file__).parents[1] / "benchmarks" / "workbook_benchmark.py"))
    result = namespace["run"](rows=5, columns=3)
    assert result["input"]["cells"] == 30
    assert result["measurements"]["compact_ai_context"]["bytes"] > 0
    assert result["measurements"]["canonical_workbook"]["fidelity"] == "parsed"
