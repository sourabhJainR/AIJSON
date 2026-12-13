import json
from pathlib import Path

import pytest

from aijson import AIEvent


def test_shared_event_conformance_vectors():
    vectors = json.loads(
        (Path(__file__).parents[1] / "conformance/vectors/events.json").read_text()
    )["vectors"]
    for vector in vectors:
        if vector["valid"]:
            AIEvent.from_dict(vector["event"])
        else:
            with pytest.raises((TypeError, ValueError)):
                AIEvent.from_dict(vector["event"])
