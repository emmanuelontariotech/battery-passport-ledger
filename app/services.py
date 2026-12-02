"""Application services implementing the proposed battery-passport workflow."""

from __future__ import annotations

import io
import re
import threading
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg

from .blockchain import Blockchain, utc_now
from .errors import PassportError
from .models import Battery, Event, Participant
from .permissions import EVENT_LABELS, ROLE_LABELS, validate_event_rule
from .repository import JsonStore
from .security import KeyStore, sha256_bytes

VALIDATOR_ID = "consortium-validator"
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
BATTERY_ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,39}$")

ORGANIZATIONS = [
    (VALIDATOR_ID, "Ontario Consortium Validator", "VALIDATOR"),
    ("northstar-battery", "Northstar Battery Works", "MANUFACTURER"),
    ("ontario-ev-motors", "Ontario EV Motors", "VEHICLE_MANUFACTURER"),
    ("fleetnorth-logistics", "FleetNorth Logistics", "FLEET_OPERATOR"),
    ("revolt-service", "ReVolt Service Centre", "SERVICE_PROVIDER"),
    ("circularcell", "CircularCell Recycling", "RECYCLER"),
    ("battery-assurance", "Battery Assurance Canada", "AUDITOR"),
    ("public-viewer", "Public passport viewer", "PUBLIC_VIEWER"),
]


class PassportService:
    def __init__(self, data_dir: str | Path, seed_demo: bool = True):
        self.data_dir = Path(data_dir)
        self.store = JsonStore(self.data_dir)
        self.keys = KeyStore(self.data_dir)
        self._lock = threading.RLock()
        self.participants: dict[str, Participant] = {}
        self.batteries: dict[str, Battery] = {}
        self.chain = Blockchain()

        if self.store.exists():
            self._restore()
        else:
            self._create_participants()
            self.chain.create_genesis(VALIDATOR_ID, self.keys)
            self._save()
            if seed_demo:
                self._seed_demonstration()

    def _create_participants(self) -> None:
        for organization_id, name, role in ORGANIZATIONS:
            public_key, certificate_id = self.keys.ensure_keypair(organization_id)
            self.participants[organization_id] = Participant(
                organization_id=organization_id,
                organization_name=name,
                role=role,
                public_key=public_key,
                signer_certificate_id=certificate_id,
            )

    def _restore(self) -> None:
        state = self.store.load()
        self.participants = {
            value["organization_id"]: Participant(**value)
            for value in state["participants"]
        }
        self.batteries = {
            value["battery_id"]: Battery.from_dict(value)
            for value in state["batteries"]
        }
        self.chain = Blockchain.from_list(state["blocks"])

    def _save(self) -> None:
        state = {
            "version": 1,
            "participants": [asdict(item) for item in self.participants.values()],
            "batteries": [
                item.to_dict()
                for item in sorted(
                    self.batteries.values(), key=lambda battery: battery.battery_id
                )
            ],
            "blocks": self.chain.to_list(),
        }
        self.store.save(state)

    def _actor(self, organization_id: str) -> Participant:
        actor = self.participants.get(organization_id)
        if actor is None:
            raise PassportError("Unknown organization account.", 403, "UNKNOWN_ACCOUNT")
        return actor

    def _battery(self, battery_id: str) -> Battery:
        battery = self.batteries.get(battery_id.strip().upper())
        if battery is None:
            raise PassportError("Battery passport not found.", 404, "BATTERY_NOT_FOUND")
        return battery

    @staticmethod
    def _validate_document(document: bytes) -> None:
        if not document:
            raise PassportError(
                "An evidence document is required.", 400, "DOCUMENT_REQUIRED"
            )
        if len(document) > MAX_DOCUMENT_BYTES:
            raise PassportError(
                "Evidence documents are limited to 2 MB in this prototype.",
                413,
                "DOCUMENT_TOO_LARGE",
            )

    @staticmethod
    def _reference(value: str) -> str:
        reference = value.strip()
        if not reference or len(reference) > 300:
            raise PassportError(
                "Provide an off-chain evidence reference of 1–300 characters.",
                400,
                "INVALID_EVIDENCE_REFERENCE",
            )
        return reference

    def participant_list(self) -> list[dict[str, Any]]:
        return [
            participant.to_public_dict()
            for participant in self.participants.values()
            if participant.role != "VALIDATOR"
        ]

    def battery_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    **battery.to_dict(),
                    "current_custodian_name": self.participants[
                        battery.current_custodian_id
                    ].organization_name,
                    "manufacturer_name": self.participants[
                        battery.manufacturer_id
                    ].organization_name,
                    "event_count": len(self.chain.battery_events(battery.battery_id)),
                }
                for battery in sorted(
                    self.batteries.values(),
                    key=lambda item: item.updated_at,
                    reverse=True,
                )
            ]

    def chain_status(self) -> dict[str, Any]:
        with self._lock:
            errors = self.chain.validate(self.participants, self.keys)
            return {
                "valid": not errors,
                "errors": errors,
                "block_count": len(self.chain.blocks),
                "event_count": sum(len(block.events) for block in self.chain.blocks),
                "latest_block_hash": self.chain.blocks[-1].hash,
                "consensus_model": "Single-validator permissioned demonstration",
            }

    def block_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    **block.to_dict(),
                    "event_count": len(block.events),
                }
                for block in reversed(self.chain.blocks)
            ]

    def passport(self, battery_id: str) -> dict[str, Any]:
        with self._lock:
            battery = self._battery(battery_id)
            history = []
            for block, event in self.chain.battery_events(battery.battery_id):
                signer = self.participants.get(event.organization_id)
                signature_valid = bool(
                    signer
                    and signer.signer_certificate_id == event.signer_certificate_id
                    and self.keys.verify(
                        signer.public_key, event.signed_payload(), event.signature
                    )
                )
                history.append(
                    {
                        **event.to_dict(),
                        "event_label": EVENT_LABELS.get(
                            event.event_type, event.event_type
                        ),
                        "organization_name": signer.organization_name
                        if signer
                        else "Unknown organization",
                        "signer_role": signer.role if signer else "UNKNOWN",
                        "block_index": block.index,
                        "block_hash": block.hash,
                        "verification_status": "VERIFIED"
                        if signature_valid
                        else "INVALID",
                    }
                )
            return {
                "battery": {
                    **battery.to_dict(),
                    "current_custodian_name": self.participants[
                        battery.current_custodian_id
                    ].organization_name,
                    "manufacturer_name": self.participants[
                        battery.manufacturer_id
                    ].organization_name,
                },
                "events": history,
                "chain_valid": not self.chain.validate(self.participants, self.keys),
            }

    def register_battery(
        self,
        actor_id: str,
        battery_id: str,
        model: str,
        chemistry: str,
        nominal_capacity_kwh: str | float,
        manufacture_date: str,
        document: bytes,
        evidence_reference: str,
        evidence_filename: str = "evidence.bin",
    ) -> dict[str, Any]:
        with self._lock:
            actor = self._actor(actor_id)
            if actor.role != "MANUFACTURER":
                raise PassportError(
                    "Only an authorized battery manufacturer can register a battery.",
                    403,
                    "ROLE_NOT_AUTHORIZED",
                )

            normalized_id = battery_id.strip().upper()
            if not BATTERY_ID_PATTERN.fullmatch(normalized_id):
                raise PassportError(
                    "Battery ID must be 3–40 characters using letters, numbers, or hyphens.",
                    400,
                    "INVALID_BATTERY_ID",
                )
            if normalized_id in self.batteries:
                raise PassportError(
                    "A battery with this identifier is already registered.",
                    409,
                    "DUPLICATE_BATTERY_ID",
                )
            self._validate_document(document)
            reference = self._reference(evidence_reference)
            model = model.strip()
            chemistry = chemistry.strip()
            if not model or len(model) > 100 or not chemistry or len(chemistry) > 100:
                raise PassportError(
                    "Model and chemistry are required and must be at most 100 characters."
                )
            try:
                capacity = float(nominal_capacity_kwh)
                if not 0 < capacity <= 1000:
                    raise ValueError
            except (TypeError, ValueError):
                raise PassportError(
                    "Nominal capacity must be greater than 0 and at most 1000 kWh."
                ) from None
            try:
                datetime.strptime(manufacture_date, "%Y-%m-%d")
            except ValueError:
                raise PassportError(
                    "Manufacture date must use YYYY-MM-DD format."
                ) from None

            timestamp = utc_now()
            event = Event(
                battery_id=normalized_id,
                event_id=f"EVT-{uuid.uuid4().hex}",
                event_type="REGISTERED",
                event_timestamp=timestamp,
                organization_id=actor.organization_id,
                signer_certificate_id=actor.signer_certificate_id,
                document_hash=sha256_bytes(document),
                off_chain_reference=reference,
                details={
                    "model": model,
                    "chemistry": chemistry,
                    "nominal_capacity_kwh": capacity,
                    "manufacture_date": manufacture_date,
                    "evidence_filename": Path(evidence_filename).name[:160],
                },
            )
            event.signature = self.keys.sign(
                actor.organization_id, event.signed_payload()
            )
            self.chain.append_block([event], VALIDATOR_ID, self.keys)
            battery = Battery(
                battery_id=normalized_id,
                model=model,
                chemistry=chemistry,
                nominal_capacity_kwh=capacity,
                manufacture_date=manufacture_date,
                manufacturer_id=actor.organization_id,
                current_custodian_id=actor.organization_id,
                registered_at=timestamp,
                updated_at=timestamp,
                latest_event_id=event.event_id,
            )
            self.batteries[normalized_id] = battery
            self._save()
            return self.passport(normalized_id)

    def submit_event(
        self,
        actor_id: str,
        battery_id: str,
        event_type: str,
        document: bytes,
        evidence_reference: str,
        details: dict[str, Any] | None = None,
        corrects_event_id: str | None = None,
        path_battery_id: str | None = None,
        evidence_filename: str = "evidence.bin",
    ) -> dict[str, Any]:
        with self._lock:
            normalized_id = battery_id.strip().upper()
            if path_battery_id and path_battery_id.strip().upper() != normalized_id:
                raise PassportError(
                    "The battery ID in the event does not match the passport route.",
                    409,
                    "BATTERY_ID_MISMATCH",
                )
            battery = self._battery(normalized_id)
            actor = self._actor(actor_id)
            event_type = event_type.strip().upper()
            self._validate_document(document)
            reference = self._reference(evidence_reference)
            event_details = dict(details or {})
            event_details["evidence_filename"] = Path(evidence_filename).name[:160]
            if "notes" in event_details:
                event_details["notes"] = str(event_details["notes"]).strip()[:500]

            if event_type == "CORRECTED":
                if not corrects_event_id:
                    raise PassportError(
                        "A correction must reference the original event ID.",
                        400,
                        "CORRECTION_TARGET_REQUIRED",
                    )
                found = self.chain.find_event(corrects_event_id)
                if found is None or found[1].battery_id != battery.battery_id:
                    raise PassportError(
                        "The event being corrected does not belong to this battery.",
                        404,
                        "CORRECTION_TARGET_NOT_FOUND",
                    )
                original = found[1]
                if original.organization_id != actor.organization_id:
                    raise PassportError(
                        "Corrections must be signed by the organization that created the original event.",
                        403,
                        "CORRECTION_SIGNER_MISMATCH",
                    )
                if original.event_type == "CORRECTED":
                    raise PassportError(
                        "Correct the original lifecycle event rather than another correction.",
                        409,
                        "INVALID_CORRECTION_TARGET",
                    )
                next_state = battery.lifecycle_state
            else:
                next_state = validate_event_rule(
                    actor, battery, event_type, event_details
                )

            if event_type == "TRANSFERRED":
                target_id = event_details.get("new_custodian_id")
                target = self.participants.get(target_id)
                if target is None or not target.active or target.role in {
                    "PUBLIC_VIEWER",
                    "VALIDATOR",
                    "AUDITOR",
                }:
                    raise PassportError(
                        "The receiving organization is not an operational consortium member.",
                        400,
                        "INVALID_CUSTODY_TARGET",
                    )

            event = Event(
                battery_id=battery.battery_id,
                event_id=f"EVT-{uuid.uuid4().hex}",
                event_type=event_type,
                event_timestamp=utc_now(),
                organization_id=actor.organization_id,
                signer_certificate_id=actor.signer_certificate_id,
                document_hash=sha256_bytes(document),
                off_chain_reference=reference,
                previous_event_id=battery.latest_event_id,
                corrects_event_id=corrects_event_id,
                details=event_details,
            )
            event.signature = self.keys.sign(
                actor.organization_id, event.signed_payload()
            )
            self.chain.append_block([event], VALIDATOR_ID, self.keys)
            battery.lifecycle_state = next_state
            if event_type == "TRANSFERRED":
                battery.current_custodian_id = event_details["new_custodian_id"]
            battery.updated_at = event.event_timestamp
            battery.latest_event_id = event.event_id
            self._save()
            return self.passport(battery.battery_id)

    def verify_document(
        self, battery_id: str, event_id: str, document: bytes
    ) -> dict[str, Any]:
        import hmac

        self._validate_document(document)
        with self._lock:
            battery = self._battery(battery_id)
            found = self.chain.find_event(event_id)
            if found is None or found[1].battery_id != battery.battery_id:
                raise PassportError(
                    "Evidence event not found in this passport.",
                    404,
                    "EVENT_NOT_FOUND",
                )
            block, event = found
            calculated_hash = sha256_bytes(document)
            matches = hmac.compare_digest(calculated_hash, event.document_hash)
            return {
                "matches": matches,
                "battery_id": battery.battery_id,
                "event_id": event.event_id,
                "event_type": event.event_type,
                "block_index": block.index,
                "expected_hash": event.document_hash,
                "calculated_hash": calculated_hash,
                "message": "Document matches the committed SHA-256 hash."
                if matches
                else "Document content has changed; the calculated hash differs.",
            }

    def qr_svg(self, battery_id: str, base_url: str) -> bytes:
        from urllib.parse import quote

        battery = self._battery(battery_id)
        passport_url = f"{base_url.rstrip('/')}/?battery={quote(battery.battery_id)}#passport"
        code = qrcode.QRCode(version=None, box_size=8, border=2)
        code.add_data(passport_url)
        code.make(fit=True)
        image = code.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        output = io.BytesIO()
        image.save(output)
        return output.getvalue()

    @staticmethod
    def _demo_document(label: str) -> bytes:
        return (
            "Battery Passport Ledger — demonstration evidence\n"
            f"{label}\n"
            "This file represents an off-chain certificate or inspection report.\n"
        ).encode("utf-8")

    def _seed_demonstration(self) -> None:
        records = [
            ("BAT-EV-2026-001", "NS-75 Long Range", "NMC", 75.0),
            ("BAT-EV-2026-002", "NS-62 Standard", "LFP", 62.0),
            ("BAT-EV-2024-003", "NS-58 Fleet", "NMC", 58.0),
        ]
        for battery_id, model, chemistry, capacity in records:
            self.register_battery(
                "northstar-battery",
                battery_id,
                model,
                chemistry,
                capacity,
                "2024-03-18" if "2024" in battery_id else "2026-01-22",
                self._demo_document(f"{battery_id} production certificate"),
                f"demo://production/{battery_id}/certificate.txt",
                "production-certificate.txt",
            )

        self.submit_event(
            "northstar-battery", "BAT-EV-2026-001", "TRANSFERRED",
            self._demo_document("Factory dispatch record"),
            "demo://custody/BAT-EV-2026-001/dispatch.txt",
            {"new_custodian_id": "ontario-ev-motors", "notes": "Factory acceptance complete."},
        )
        self.submit_event(
            "ontario-ev-motors", "BAT-EV-2026-001", "INSTALLED",
            self._demo_document("Vehicle installation record VIN-DEMO-001"),
            "demo://installation/BAT-EV-2026-001/vehicle.txt",
            {"asset_reference": "VIN-DEMO-001"},
        )
        self.submit_event(
            "ontario-ev-motors", "BAT-EV-2026-001", "TRANSFERRED",
            self._demo_document("Fleet delivery record"),
            "demo://custody/BAT-EV-2026-001/fleet-delivery.txt",
            {"new_custodian_id": "fleetnorth-logistics"},
        )
        self.submit_event(
            "revolt-service", "BAT-EV-2026-001", "SERVICED",
            self._demo_document("Inspection: state of health 94%"),
            "demo://service/BAT-EV-2026-001/inspection-001.txt",
            {"state_of_health_percent": 94, "notes": "No safety faults detected."},
        )
        self.submit_event(
            "battery-assurance", "BAT-EV-2026-001", "CONDITION_REPORTED",
            self._demo_document("Independent condition verification"),
            "demo://audit/BAT-EV-2026-001/condition.txt",
            {"state_of_health_percent": 94, "recommendation": "CONTINUE_USE"},
        )

        self.submit_event(
            "northstar-battery", "BAT-EV-2024-003", "TRANSFERRED",
            self._demo_document("Factory dispatch record"),
            "demo://custody/BAT-EV-2024-003/dispatch.txt",
            {"new_custodian_id": "ontario-ev-motors"},
        )
        self.submit_event(
            "ontario-ev-motors", "BAT-EV-2024-003", "INSTALLED",
            self._demo_document("Vehicle installation record VIN-DEMO-003"),
            "demo://installation/BAT-EV-2024-003/vehicle.txt",
            {"asset_reference": "VIN-DEMO-003"},
        )
        self.submit_event(
            "ontario-ev-motors", "BAT-EV-2024-003", "TRANSFERRED",
            self._demo_document("Fleet delivery record"),
            "demo://custody/BAT-EV-2024-003/fleet-delivery.txt",
            {"new_custodian_id": "fleetnorth-logistics"},
        )
        self.submit_event(
            "fleetnorth-logistics", "BAT-EV-2024-003", "RETIRED",
            self._demo_document("Vehicle retirement record"),
            "demo://retirement/BAT-EV-2024-003/retirement.txt",
            {"reason": "End of vehicle service life"},
        )
        self.submit_event(
            "fleetnorth-logistics", "BAT-EV-2024-003", "TRANSFERRED",
            self._demo_document("Recycler chain-of-custody record"),
            "demo://custody/BAT-EV-2024-003/recycler.txt",
            {"new_custodian_id": "circularcell"},
        )
        self.submit_event(
            "battery-assurance", "BAT-EV-2024-003", "CONDITION_REPORTED",
            self._demo_document("State of health 81%; suitable for stationary storage"),
            "demo://audit/BAT-EV-2024-003/condition.txt",
            {"state_of_health_percent": 81, "recommendation": "REPURPOSE"},
        )
        self.submit_event(
            "circularcell", "BAT-EV-2024-003", "REPURPOSED",
            self._demo_document("Second-life stationary storage certification"),
            "demo://second-life/BAT-EV-2024-003/repurposed.txt",
            {"application": "Stationary energy storage"},
        )
