"""Serializable domain and blockchain data structures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .security import sha256_json


@dataclass
class Participant:
    organization_id: str
    organization_name: str
    role: str
    public_key: str
    signer_certificate_id: str
    active: bool = True

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "organization_id": self.organization_id,
            "organization_name": self.organization_name,
            "role": self.role,
            "signer_certificate_id": self.signer_certificate_id,
            "active": self.active,
        }


@dataclass
class Event:
    battery_id: str
    event_id: str
    event_type: str
    event_timestamp: str
    organization_id: str
    signer_certificate_id: str
    document_hash: str
    off_chain_reference: str
    previous_event_id: str | None = None
    corrects_event_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    signature: str = ""

    def signed_payload(self) -> dict[str, Any]:
        """Only these fields are signed; the signature itself is excluded."""
        return {
            "battery_id": self.battery_id,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "event_timestamp": self.event_timestamp,
            "organization_id": self.organization_id,
            "signer_certificate_id": self.signer_certificate_id,
            "document_hash": self.document_hash,
            "off_chain_reference": self.off_chain_reference,
            "previous_event_id": self.previous_event_id,
            "corrects_event_id": self.corrects_event_id,
            "details": self.details,
        }

    def event_hash(self) -> str:
        return sha256_json(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Event":
        return cls(**value)


@dataclass
class Battery:
    battery_id: str
    model: str
    chemistry: str
    nominal_capacity_kwh: float
    manufacture_date: str
    manufacturer_id: str
    current_custodian_id: str
    lifecycle_state: str = "REGISTERED"
    registered_at: str = ""
    updated_at: str = ""
    latest_event_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Battery":
        return cls(**value)


@dataclass
class Block:
    index: int
    timestamp: str
    previous_hash: str
    merkle_root: str
    validator_id: str
    events: list[Event] = field(default_factory=list)
    hash: str = ""
    validator_signature: str = ""

    def header_payload(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "timestamp": self.timestamp,
            "previous_hash": self.previous_hash,
            "merkle_root": self.merkle_root,
            "validator_id": self.validator_id,
        }

    def calculate_hash(self) -> str:
        return sha256_json(self.header_payload())

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.header_payload(),
            "events": [event.to_dict() for event in self.events],
            "hash": self.hash,
            "validator_signature": self.validator_signature,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Block":
        return cls(
            index=value["index"],
            timestamp=value["timestamp"],
            previous_hash=value["previous_hash"],
            merkle_root=value["merkle_root"],
            validator_id=value["validator_id"],
            events=[Event.from_dict(event) for event in value["events"]],
            hash=value["hash"],
            validator_signature=value["validator_signature"],
        )
