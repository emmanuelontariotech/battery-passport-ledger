import pytest

from app.errors import PassportError
from app.security import canonical_json, sha256_bytes


def test_canonical_json_and_sha256_are_deterministic():
    first = {"battery_id": "BAT-1", "capacity": 75, "active": True}
    second = {"active": True, "capacity": 75, "battery_id": "BAT-1"}
    assert canonical_json(first) == canonical_json(second)
    assert sha256_bytes(canonical_json(first)) == sha256_bytes(canonical_json(second))
    assert sha256_bytes(b"report") != sha256_bytes(b"report ")


def test_event_signature_detects_payload_change(service, registered_battery):
    event = service.chain.blocks[1].events[0]
    signer = service.participants[event.organization_id]
    assert service.keys.verify(signer.public_key, event.signed_payload(), event.signature)
    event.document_hash = "0" * 64
    assert not service.keys.verify(signer.public_key, event.signed_payload(), event.signature)
    errors = service.chain.validate(service.participants, service.keys)
    assert any("Merkle root mismatch" in item for item in errors)
    assert any("event signature is invalid" in item for item in errors)


def test_chain_detects_broken_previous_hash_link(service, registered_battery):
    service.submit_event(
        "northstar-battery", "BAT-TEST-001", "TRANSFERRED",
        b"dispatch", "test://dispatch", {"new_custodian_id": "ontario-ev-motors"}
    )
    service.chain.blocks[2].previous_hash = "f" * 64
    errors = service.chain.validate(service.participants, service.keys)
    assert any("previous-hash link is broken" in item for item in errors)
    assert any("block hash mismatch" in item for item in errors)


def test_chain_detects_validator_signature_tampering(service, registered_battery):
    service.chain.blocks[1].validator_signature = "AAAA"
    errors = service.chain.validate(service.participants, service.keys)
    assert any("validator signature is invalid" in item for item in errors)


def test_empty_and_oversized_documents_are_rejected(service, registered_battery):
    with pytest.raises(PassportError) as empty:
        service.verify_document("BAT-TEST-001", registered_battery["events"][0]["event_id"], b"")
    assert empty.value.code == "DOCUMENT_REQUIRED"

    with pytest.raises(PassportError) as oversized:
        service.register_battery(
            "northstar-battery", "BAT-TOO-LARGE", "Pack", "LFP", 50,
            "2026-01-01", b"x" * (2 * 1024 * 1024 + 1), "test://large"
        )
    assert oversized.value.status_code == 413
