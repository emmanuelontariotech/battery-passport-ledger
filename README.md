# Battery Passport Ledger

A self-contained Python web implementation of the group proposal **“Permissioned Blockchain-Enabled Digital Battery Passports.”** It is an academic demonstrator, not a production regulatory registry.

## What is implemented

- Manufacturer-only battery registration with duplicate-ID prevention.
- Signed, hash-linked lifecycle events for installation, service, custody transfer, retirement, condition assessment, repurposing, and recycling.
- Role, custody, lifecycle-state, and correction-ownership validation.
- SHA-256 hashes of supplied evidence documents; document contents are processed in memory and are not persisted.
- ECDSA P-256 participant and validator signatures over canonical JSON.
- Merkle-rooted blocks, previous-hash links, and full chain verification.
- Battery passport timeline, QR identifier, registry, block explorer, participant certificates, and evidence verification interface.
- Append-only corrections that reference, but never edit, the original event.
- Local JSON persistence with automatically generated demonstration keys and sample lifecycle records.

## Alignment with the proposal

| Proposal requirement | Implementation |
|---|---|
| Battery registration and unique identifiers | `PassportService.register_battery()` and the battery registry |
| Role-based organization accounts | `app/permissions.py` and the organization selector |
| Signed event reports | `Event.signed_payload()` and `KeyStore.sign()` |
| Lifecycle-aware smart-contract logic | `validate_event_rule()` plus custody/correction checks in `services.py` |
| Hash-linked blockchain | `app/blockchain.py` and `app/models.py` |
| Off-chain document references and hashes | Multipart API routes, `sha256_bytes()`, and `verify_document()` |
| QR battery identifiers | `/api/batteries/<battery_id>/qr.svg` |
| Tamper detection | `Blockchain.validate()` and the evidence verification screen |

The report’s second prototype condition is interpreted as rejecting a duplicate/identical battery identifier. An additional test rejects a transfer where the current and receiving custody IDs are identical, and another rejects mismatched battery IDs between an event and its route.

## Run locally

Python 3.11 or newer is recommended.

### Windows PowerShell

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Open **http://localhost:3000**. On the first run, the application creates `data/state.json`, demonstration keys, three sample batteries, and their signed lifecycle histories. Runtime data is deliberately excluded from Git.

To start over, stop the server and delete the generated `data/` directory. The next run creates fresh demonstration data and keys.

## Demonstration flow

1. **Manufacturer-only action:** with `ReVolt Service Centre` selected, attempt to register a battery. The backend returns `403 ROLE_NOT_AUTHORIZED` and no block is added.
2. **Duplicate identifier:** switch to `Northstar Battery Works` and register the existing ID `BAT-EV-2026-001`. The backend returns `409 DUPLICATE_BATTERY_ID`.
3. **Valid timeline update:** register a new battery, transfer custody from Northstar to Ontario EV Motors, switch to Ontario EV Motors, and submit `Installed in vehicle`. The passport state becomes `INSTALLED` and the signed timeline grows.
4. **Evidence integrity:** after creating an event, open its verification action. Supply the original file to see `Evidence intact`; change one byte in a copy and verify that copy to see `Evidence mismatch` with different hashes.
5. **Chain validation:** open Block explorer and select **Run full validation**. Hashes, links, Merkle roots, certificates, event signatures, and validator signatures are checked.

The organization selector simulates switching consortium members; it is intentionally not presented as authentication. The backend independently enforces the selected account’s role and custody rules.

## Tests

```bash
python -m pytest -q
```

Verification completed for this delivery:

- **24 automated tests passed**, including the four required proposal conditions.
- **29 real-browser checks passed**, covering navigation, registration, authorization rejection, custody transfer, installation, original/altered evidence, block expansion, chain validation, and 375 px mobile layouts.
- No unexpected browser console errors, 404 responses, or 5xx responses were observed. The deliberate 403 authorization rejection was expected.

Test files are organized as follows:

- `tests/test_required.py` — the four proposal conditions.
- `tests/test_security.py` — deterministic hashing, signature tampering, broken links, validator tampering, and document limits.
- `tests/test_lifecycle.py` — custody, invalid transitions, corrections, terminal state, ID mismatch, and persistence.
- `tests/test_api.py` — health, security headers, registration, errors, QR output, blocks, and document verification.

## Source map

```text
app/
  __init__.py       Flask factory, errors, and browser security headers
  api.py            JSON, registration, event, QR, and verification routes
  blockchain.py     Genesis, block sealing, Merkle roots, and validation
  models.py         Participant, Event, Battery, and Block structures
  permissions.py    Role and lifecycle state-machine rules
  repository.py     Atomic JSON state persistence
  security.py       Canonical JSON, SHA-256, ECDSA keys and signatures
  services.py       Passport workflow, custody, corrections, and demo seed
  static/           Self-contained HTML, CSS, JavaScript, fonts, and icon
run.py              Development entry point on port 3000
tests/              Automated test suite
```

## Local Git history and GitHub

The submission ZIP includes the `.git` directory. After extracting it, inspect the real local history with:

```bash
git log --oneline
git config user.name
git config user.email
```

The commits use **Emmanuel Onoja** and the GitHub no-reply email associated with `emmanuelontariotech`. To publish the existing history, create an empty repository on that GitHub account, then run:

```bash
git remote add origin https://github.com/emmanuelontariotech/battery-passport-ledger.git
git push -u origin main
```

Authenticate yourself through GitHub CLI or your credential manager. No credentials are included in this project.

## Libraries and licenses

- Flask — BSD 3-Clause
- cryptography — Apache 2.0 / BSD
- qrcode — BSD
- waitress — ZPL 2.1
- pytest — MIT
- Inter and JetBrains Mono — SIL Open Font License; license notices are bundled beside the fonts

Application logic and interface code were written for this project from the submitted proposal. The project uses no external blockchain framework; this keeps the block, validation, hashing, and signature logic visible for the implementation rubric.

## Prototype limitations

- A single local validator demonstrates permissioned sealing; it does not implement distributed consensus, networking, Hyperledger Fabric, or Ethereum deployment.
- Demonstration private keys are generated under `data/keys/` and are excluded from Git. Production requires secure managed key storage, rotation, revocation, transport encryption, and administrative MFA.
- Uploaded evidence content is not persisted. `off_chain_reference` represents a future encrypted document repository.
- The chain detects changes to records and documents; it cannot prove that a sensor measurement or submitted real-world claim is true.
- JSON storage is appropriate for this classroom prototype, not a multi-node production consortium.
