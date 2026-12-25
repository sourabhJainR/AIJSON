import json
from pathlib import Path

import pytest

from aijson.workbook import Workbook


def test_shared_workbook_vectors():
    suite = json.loads((Path(__file__).parent.parent / "conformance/vectors/workbook.json").read_text())
    for vector in suite["vectors"]:
        try:
            Workbook.from_dict(vector["workbook"])
            accepted = True
        except (TypeError, ValueError, KeyError):
            accepted = False
        assert accepted is vector["valid"], vector["name"]
