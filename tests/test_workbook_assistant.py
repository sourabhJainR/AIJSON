import pytest

from aijson import Cell, Sheet, Workbook
from aijson.workbook_assistant import GoogleSheetsConnector, propose_workbook_action


class StubProvider:
    def __init__(self, proposal):
        self.proposal = proposal
        self.request = None

    def propose(self, request):
        self.request = request
        return self.proposal


class StubSheetsTransport:
    def __init__(self):
        self.writes = []
        self.resource = {
            "spreadsheetId": "sheet-123",
            "properties": {"title": "Remote"},
            "sheets": [{
                "properties": {"sheetId": 1, "title": "Data"},
                "data": [{"rowData": [{"values": [
                    {"userEnteredValue": {"stringValue": "Name"}},
                    {"userEnteredValue": {"numberValue": 12}},
                ]}]}],
            }],
        }

    def read_resource(self, spreadsheet_id, credentials):
        assert spreadsheet_id == "sheet-123"
        assert credentials == "token"
        return self.resource

    def write_resource(self, spreadsheet_id, resource, credentials):
        self.writes.append((spreadsheet_id, resource, credentials))


def sample_workbook():
    return Workbook(sheets=[Sheet(id="s", name="Data", cells=[
        Cell("A1", value={"type": "string", "value": "Name"}),
        Cell("B1", value={"type": "number", "value": 12}),
        Cell("A2", value={"type": "string", "value": "Ada"}),
        Cell("B2", value={"type": "number", "value": 20}),
    ])])


def test_provider_proposes_provenance_backed_read_only_query():
    provider = StubProvider({"operation": "query_range", "sheet": "Data", "range": "A1:B1"})
    result = propose_workbook_action(sample_workbook(), "Show the first row", provider)
    assert result["result"]["values"] == [["Name", 12]]
    assert result["result"]["provenance"][0][1] == {"sheet": "Data", "cell": "B1"}
    assert result["applied"] is False
    assert result["requires_approval"] is False
    assert provider.request["allowed_operations"]


def test_provider_transform_is_preview_only_and_needs_approval():
    workbook = sample_workbook()
    provider = StubProvider({"operation": "formula_suggestion", "sheet": "Data",
                             "cell": "C1", "formula": "=B1*2"})
    result = propose_workbook_action(workbook, "Suggest a doubled value", provider)
    assert result["requires_approval"] is True
    assert result["applied"] is False
    assert not any(cell.address == "C1" for cell in workbook.sheets[0].cells)


def test_provider_cannot_request_unlisted_or_extra_plan_fields():
    provider = StubProvider({"operation": "run_python", "code": "print(1)"})
    with pytest.raises(ValueError, match="unsupported workbook action"):
        propose_workbook_action(sample_workbook(), "Run code", provider)


def test_google_sheets_connector_requires_credentials_and_write_approval():
    transport = StubSheetsTransport()
    connector = GoogleSheetsConnector(transport)
    with pytest.raises(PermissionError):
        connector.read_workbook("sheet-123", credentials=None)
    workbook, _ = connector.read_workbook("sheet-123", credentials="token")
    assert workbook.title == "Remote"
    assert workbook.sheets[0].cells[1].value["value"] == 12
    with pytest.raises(PermissionError):
        connector.write_workbook("sheet-123", workbook, credentials="token")
    connector.write_workbook("sheet-123", workbook, credentials="token", approved=True)
    assert len(transport.writes) == 1


def test_provider_can_request_schema_inference_and_quality_checks():
    provider = StubProvider({"operation": "infer_schema", "sheet": "Data", "range": "A1:B2"})
    result = propose_workbook_action(sample_workbook(), "Infer columns", provider)
    assert result["result"]["fields"][1]["inferred_type"] == "number"


def test_google_sheets_connector_rejects_empty_credentials_and_invalid_transport():
    with pytest.raises(TypeError, match="read_resource"):
        GoogleSheetsConnector(object())
    connector = GoogleSheetsConnector(StubSheetsTransport())
    for credentials in (None, "", {}, [], 0):
        with pytest.raises(PermissionError, match="credentials"):
            connector.read_workbook("sheet-123", credentials=credentials)
