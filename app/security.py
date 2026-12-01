"""Cryptographic primitives used by the battery passport ledger.

The prototype uses ECDSA over the NIST P-256 curve with SHA-256. Private
keys are generated locally for demonstration organizations. A production
consortium would keep these keys in an HSM or managed key vault instead.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import (
    EllipticCurvePrivateKey,
    EllipticCurvePublicKey,
)


def canonical_json(value: Any) -> bytes:
    """Return deterministic UTF-8 JSON bytes for hashing and signing."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json(value))


def load_public_key(pem: str) -> EllipticCurvePublicKey:
    key = serialization.load_pem_public_key(pem.encode("ascii"))
    if not isinstance(key, EllipticCurvePublicKey):
        raise ValueError("Participant public key is not an elliptic-curve key")
    return key


class KeyStore:
    """Local demonstration key store; private keys never enter ledger state."""

    def __init__(self, data_dir: str | Path):
        self.key_dir = Path(data_dir) / "keys"
        self.key_dir.mkdir(parents=True, exist_ok=True)
        self._private_keys: dict[str, EllipticCurvePrivateKey] = {}
        self._public_pem: dict[str, str] = {}

    def ensure_keypair(self, participant_id: str) -> tuple[str, str]:
        """Create or load a key pair and return (public PEM, certificate ID)."""
        if participant_id in self._public_pem:
            public_pem = self._public_pem[participant_id]
            return public_pem, self.certificate_id(public_pem)

        safe_name = "".join(
            character if character.isalnum() or character == "-" else "-"
            for character in participant_id
        )
        private_path = self.key_dir / f"{safe_name}-private.pem"
        public_path = self.key_dir / f"{safe_name}-public.pem"

        if private_path.exists() and public_path.exists():
            private_key = serialization.load_pem_private_key(
                private_path.read_bytes(), password=None
            )
            if not isinstance(private_key, EllipticCurvePrivateKey):
                raise ValueError("Participant private key has the wrong type")
            public_pem = public_path.read_text(encoding="ascii")
            if load_public_key(public_pem).public_numbers() != private_key.public_key().public_numbers():
                raise ValueError(f"Mismatched key pair for {participant_id}")
        else:
            private_key = ec.generate_private_key(ec.SECP256R1())
            public_key = private_key.public_key()
            private_bytes = private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            public_bytes = public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            private_path.write_bytes(private_bytes)
            public_path.write_bytes(public_bytes)
            try:
                os.chmod(private_path, 0o600)
            except OSError:
                # Some classroom/lab filesystems do not expose POSIX modes.
                pass
            public_pem = public_bytes.decode("ascii")

        self._private_keys[participant_id] = private_key
        self._public_pem[participant_id] = public_pem
        return public_pem, self.certificate_id(public_pem)

    @staticmethod
    def certificate_id(public_pem: str) -> str:
        fingerprint = sha256_bytes(public_pem.encode("ascii"))
        return f"CERT-P256-{fingerprint[:20].upper()}"

    def sign(self, participant_id: str, payload: Any) -> str:
        if participant_id not in self._private_keys:
            self.ensure_keypair(participant_id)
        signature = self._private_keys[participant_id].sign(
            canonical_json(payload), ec.ECDSA(hashes.SHA256())
        )
        return base64.b64encode(signature).decode("ascii")

    @staticmethod
    def verify(public_pem: str, payload: Any, encoded_signature: str) -> bool:
        try:
            signature = base64.b64decode(encoded_signature, validate=True)
            load_public_key(public_pem).verify(
                signature,
                canonical_json(payload),
                ec.ECDSA(hashes.SHA256()),
            )
            return True
        except (InvalidSignature, ValueError, TypeError):
            return False
