"""Hash-linked permissioned blockchain with signed blocks and events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from .models import Block, Event, Participant
from .security import KeyStore, sha256_bytes


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def merkle_root(events: Iterable[Event]) -> str:
    """Build a Merkle root so changing one event changes its block header."""
    hashes = [event.event_hash() for event in events]
    if not hashes:
        return sha256_bytes(b"")

    while len(hashes) > 1:
        if len(hashes) % 2:
            hashes.append(hashes[-1])
        hashes = [
            sha256_bytes(bytes.fromhex(hashes[index] + hashes[index + 1]))
            for index in range(0, len(hashes), 2)
        ]
    return hashes[0]


class Blockchain:
    def __init__(self, blocks: list[Block] | None = None):
        self.blocks = blocks or []

    def create_genesis(self, validator_id: str, keys: KeyStore) -> Block:
        if self.blocks:
            raise ValueError("Genesis block already exists")
        block = self._seal_block([], "0" * 64, validator_id, keys)
        self.blocks.append(block)
        return block

    def append_block(
        self, events: list[Event], validator_id: str, keys: KeyStore
    ) -> Block:
        if not self.blocks:
            raise ValueError("Cannot append before the genesis block")
        if not events:
            raise ValueError("A passport block must contain at least one event")
        block = self._seal_block(
            events, self.blocks[-1].hash, validator_id, keys
        )
        self.blocks.append(block)
        return block

    def _seal_block(
        self,
        events: list[Event],
        previous_hash: str,
        validator_id: str,
        keys: KeyStore,
    ) -> Block:
        block = Block(
            index=len(self.blocks),
            timestamp=utc_now(),
            previous_hash=previous_hash,
            merkle_root=merkle_root(events),
            validator_id=validator_id,
            events=events,
        )
        block.hash = block.calculate_hash()
        block.validator_signature = keys.sign(validator_id, block.header_payload())
        return block

    def all_events(self) -> Iterable[tuple[Block, Event]]:
        for block in self.blocks:
            for event in block.events:
                yield block, event

    def battery_events(self, battery_id: str) -> list[tuple[Block, Event]]:
        return [
            (block, event)
            for block, event in self.all_events()
            if event.battery_id == battery_id
        ]

    def find_event(self, event_id: str) -> tuple[Block, Event] | None:
        for block, event in self.all_events():
            if event.event_id == event_id:
                return block, event
        return None

    def validate(
        self, participants: dict[str, Participant], keys: KeyStore
    ) -> list[str]:
        """Validate structure, Merkle roots, links, and all signatures."""
        errors: list[str] = []
        if not self.blocks:
            return ["The chain has no genesis block"]

        seen_event_ids: set[str] = set()
        for position, block in enumerate(self.blocks):
            label = f"Block {position}"
            if block.index != position:
                errors.append(f"{label}: stored index is {block.index}")
            if block.merkle_root != merkle_root(block.events):
                errors.append(f"{label}: Merkle root mismatch")
            if block.hash != block.calculate_hash():
                errors.append(f"{label}: block hash mismatch")
            if position == 0:
                if block.previous_hash != "0" * 64:
                    errors.append("Genesis block: invalid previous hash")
                if block.events:
                    errors.append("Genesis block: must not contain events")
            else:
                expected = self.blocks[position - 1].hash
                if block.previous_hash != expected:
                    errors.append(f"{label}: previous-hash link is broken")
                if not block.events:
                    errors.append(f"{label}: passport block is empty")

            validator = participants.get(block.validator_id)
            if validator is None or not validator.active:
                errors.append(f"{label}: unknown or inactive validator")
            elif not keys.verify(
                validator.public_key,
                block.header_payload(),
                block.validator_signature,
            ):
                errors.append(f"{label}: validator signature is invalid")

            for event in block.events:
                event_label = f"{label} event {event.event_id}"
                if event.event_id in seen_event_ids:
                    errors.append(f"{event_label}: duplicate event identifier")
                seen_event_ids.add(event.event_id)
                participant = participants.get(event.organization_id)
                if participant is None or not participant.active:
                    errors.append(f"{event_label}: unknown or inactive signer")
                    continue
                if participant.signer_certificate_id != event.signer_certificate_id:
                    errors.append(f"{event_label}: certificate mismatch")
                if not keys.verify(
                    participant.public_key, event.signed_payload(), event.signature
                ):
                    errors.append(f"{event_label}: event signature is invalid")
        return errors

    def to_list(self) -> list[dict]:
        return [block.to_dict() for block in self.blocks]

    @classmethod
    def from_list(cls, values: list[dict]) -> "Blockchain":
        return cls([Block.from_dict(value) for value in values])
