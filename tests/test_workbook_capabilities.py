from aijson import adapter_capabilities, conversion_loss_matrix


def test_adapter_capability_manifest_and_loss_matrix_are_explicit():
    capabilities = adapter_capabilities()
    assert capabilities["csv"]["streaming"] is True
    assert capabilities["xlsx"]["features"]["styles"] == "preserved"
    assert capabilities["google-sheets-v4"]["features"]["transport"] == "host_injected"
    matrix = conversion_loss_matrix("xlsx", "csv")
    assert matrix["features"]["styles"]["status"] == "loss_expected"
