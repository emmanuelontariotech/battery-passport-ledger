"""The four prototype conditions stated in section 11.4 of the proposal."""

import pytest

from app.errors import PassportError


def test_unauthorized_account_cannot_perform_manufacturer_registration(service):
    with pytest.raises(PassportError) as error:
        service.register_battery(
            "revolt-service", "BAT-UNAUTHORIZED", "Pack", "LFP", 50,
            "2026-01-01", b"certificate", "test://certificate"
        )
    assert error.value.status_code == 403
    assert error.value.code == "ROLE_NOT_AUTHORIZED"
    assert "BAT-UNAUTHORIZED" not in service.batteries
    assert service.chain_status()["event_count"] == 0


def test_identical_duplicate_battery_id_is_rejected(service, registered_battery):
    with pytest.raises(PassportError) as error:
        service.register_battery(
            "northstar-battery", "bat-test-001", "Changed Pack", "NMC", 80,
            "2026-02-01", b"another certificate", "test://duplicate"
        )
    assert error.value.status_code == 409
    assert error.value.code == "DUPLICATE_BATTERY_ID"
    assert service.batteries["BAT-TEST-001"].model == "Test Pack 60"
    assert service.chain_status()["event_count"] == 1


def test_valid_event_updates_passport_timeline(service, registered_battery):
    service.submit_event(
        "northstar-battery", "BAT-TEST-001", "TRANSFERRED",
        b"dispatch evidence", "test://dispatch",
        {"new_custodian_id": "ontario-ev-motors"}
    )
    passport = service.submit_event(
        "ontario-ev-motors", "BAT-TEST-001", "INSTALLED",
        b"installation evidence", "test://installation",
        {"asset_reference": "VIN-TEST-001"}
    )
    assert passport["battery"]["lifecycle_state"] == "INSTALLED"
    assert [event["event_type"] for event in passport["events"]] == [
        "REGISTERED", "TRANSFERRED", "INSTALLED"
    ]
    assert passport["events"][-1]["verification_status"] == "VERIFIED"
    assert passport["events"][-1]["previous_event_id"] == passport["events"][1]["event_id"]
    assert service.chain_status()["valid"] is True


def test_changed_off_chain_document_is_detected(service, registered_battery):
    event_id = registered_battery["events"][0]["event_id"]
    original = service.verify_document(
        "BAT-TEST-001", event_id, b"original production certificate"
    )
    altered = service.verify_document(
        "BAT-TEST-001", event_id, b"original production certificate!"
    )
    assert original["matches"] is True
    assert altered["matches"] is False
    assert altered["expected_hash"] != altered["calculated_hash"]
