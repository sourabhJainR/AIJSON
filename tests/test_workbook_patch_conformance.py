import json
from pathlib import Path
from aijson import validate_workbook_patch

def test_shared_patch_vectors():
    suite=json.loads((Path(__file__).parent.parent/"conformance/vectors/workbook_patches.json").read_text())
    for vector in suite["vectors"]:
        try: validate_workbook_patch(vector["patch"]); accepted=True
        except (TypeError,ValueError): accepted=False
        assert accepted is vector["valid"], vector["name"]
