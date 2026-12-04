import pytest

from app.errors import PassportError
from app.services import PassportService


def transfer(service, battery_id, actor, target):
    return service.submit_event(
        actor, battery_id, "TRANSFERRED", b"custody evidence",
        f"test://{battery_id}/custody", {"new_custodian_id": target}
    )


def install(service, battery_id="BAT-TEST-001"):
    transfer(service, battery_id, "northstar-battery", "ontario-ev-motors")
    return service.submit_event(
        "ontario-ev-motors", battery_id, "INSTALLED", b"installation evidence",
        f"test://{battery_id}/installation", {"asset_reference": "VIN-TEST"}
    )


def test_service_event_before_installation_is_rejected(service, registered_battery):
    with pytest.raises(PassportError) as error:
        service.submit_event(
            "revolt-service", "BAT-TEST-001", "SERVICED",
            b"service report", "test://service"
        )
    assert error.value.code == "INVALID_LIFECYCLE_TRANSITION"


def test_transfer_to_identical_custodian_is_rejected(service, registered_battery):
    with pytest.raises(PassportError) as error:
        transfer(service, "BAT-TEST-001", "northstar-battery", "northstar-battery")
    assert error.value.code == "IDENTICAL_CUSTODY_IDS"


def test_noncustodian_cannot_transfer_battery(service, registered_battery):
    with pytest.raises(PassportError) as error:
        transfer(service, "BAT-TEST-001", "ontario-ev-motors", "fleetnorth-logistics")
    assert error.value.code == "CUSTODY_REQUIRED"


def test_event_and_route_battery_id_mismatch_is_rejected(service, registered_battery):
    with pytest.raises(PassportError) as error:
        service.submit_event(
            "northstar-battery", "BAT-OTHER-001", "TRANSFERRED",
            b"dispatch", "test://dispatch", {"new_custodian_id": "ontario-ev-motors"},
            path_battery_id="BAT-TEST-001"
        )
    assert error.value.code == "BATTERY_ID_MISMATCH"


def test_only_original_organization_can_append_correction(service, registered_battery):
    event_id = registered_battery["events"][0]["event_id"]
    with pytest.raises(PassportError) as error:
        service.submit_event(
            "revolt-service", "BAT-TEST-001", "CORRECTED",
            b"correction", "test://correction", corrects_event_id=event_id
        )
    assert error.value.code == "CORRECTION_SIGNER_MISMATCH"


def test_valid_correction_preserves_original_event(service, registered_battery):
    original = registered_battery["events"][0]
    passport = service.submit_event(
        "northstar-battery", "BAT-TEST-001", "CORRECTED",
        b"corrected production certificate", "test://corrected-certificate",
        {"notes": "Corrected certificate reference metadata."},
        corrects_event_id=original["event_id"]
    )
    assert passport["events"][0]["document_hash"] == original["document_hash"]
    assert passport["events"][-1]["event_type"] == "CORRECTED"
    assert passport["events"][-1]["corrects_event_id"] == original["event_id"]
    assert passport["battery"]["lifecycle_state"] == "REGISTERED"


def test_recycled_state_is_terminal(service, registered_battery):
    install(service)
    transfer(service, "BAT-TEST-001", "ontario-ev-motors", "fleetnorth-logistics")
    service.submit_event(
        "fleetnorth-logistics", "BAT-TEST-001", "RETIRED",
        b"retirement", "test://retirement"
    )
    transfer(service, "BAT-TEST-001", "fleetnorth-logistics", "circularcell")
    passport = service.submit_event(
        "circularcell", "BAT-TEST-001", "RECYCLED",
        b"recycling report", "test://recycling"
    )
    assert passport["battery"]["lifecycle_state"] == "RECYCLED"
    with pytest.raises(PassportError) as error:
        transfer(service, "BAT-TEST-001", "circularcell", "fleetnorth-logistics")
    assert error.value.code == "INVALID_LIFECYCLE_TRANSITION"


def test_state_and_keys_restore_with_valid_chain(tmp_path, registered_battery, service):
    restored = PassportService(tmp_path / "data", seed_demo=False)
    assert restored.battery_list()[0]["battery_id"] == "BAT-TEST-001"
    assert restored.chain_status()["valid"] is True
    assert restored.passport("BAT-TEST-001")["events"][0]["verification_status"] == "VERIFIED"
