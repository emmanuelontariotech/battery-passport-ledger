# Battery Passport Ledger

This is our Python implementation of the permissioned EV battery-passport proposal. A battery manufacturer registers a battery, consortium members add signed lifecycle events, and a local validator seals those events into hash-linked blocks. The web interface also supports custody transfers, QR identifiers, evidence checks, and append-only corrections.

This is a course prototype. It uses one local validator and simulated organization switching, not distributed consensus or user authentication.

## Run the project

Python 3.11 or newer is recommended.

### Windows PowerShell

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Open http://localhost:3000.

The first run creates three sample batteries, their event histories, and demonstration signing keys in `data/`. To reset the prototype, stop the server and delete that directory. Runtime records and private keys are excluded from Git.

## Suggested demonstration

1. Select **ReVolt Service Centre** and try to register a battery. The request is rejected because registration is limited to battery manufacturers.
2. Select **Northstar Battery Works** and register the existing ID `BAT-EV-2026-001`. The duplicate is rejected.
3. Register a new battery, transfer it to **Ontario EV Motors**, then select Ontario EV Motors and record installation. The new events appear in the passport timeline.
4. Open an event’s evidence check. The original file returns a match; changing even one byte in a copy returns a mismatch.
5. Open **Blocks** and run validation. The application checks block hashes, previous-hash links, Merkle roots, certificates, and signatures.

The organization selector is only a demonstration control. The server still checks the selected organization’s role, custody, and permitted lifecycle transitions.

## Tests

```bash
python -m pytest -q
```

The suite contains 24 tests. `test_required.py` covers the four conditions in the proposal. The remaining tests cover signatures, tampering, invalid transitions, custody, corrections, persistence, API responses, document limits, and QR output.

The second proposal condition is treated as a duplicate battery-ID check. Separate tests also cover identical custodian IDs during a transfer and a battery-ID mismatch between an API route and its event data.

## Code layout

| File | Purpose |
|---|---|
| `app/blockchain.py` | Block creation, Merkle roots, hash links, and chain validation |
| `app/security.py` | Canonical JSON, SHA-256, local keys, and ECDSA signatures |
| `app/permissions.py` | Role and lifecycle rules |
| `app/services.py` | Registration, events, custody, corrections, and sample data |
| `app/api.py` | HTTP routes and multipart evidence uploads |
| `app/models.py` | Participant, battery, event, and block records |
| `app/repository.py` | Atomic JSON persistence |
| `app/static/` | HTML, CSS, JavaScript, fonts, and icon |
| `tests/` | Automated test suite |

Evidence files are read into memory for hashing. Their contents are not stored; only the SHA-256 digest, filename, and supplied off-chain reference are recorded. `Blockchain.validate()` and the document-verification screen provide the two tamper checks described in the proposal.

## Git history

The ZIP includes the local `.git` directory. To inspect it:

```bash
git log --oneline
```

The commits use Emmanuel Onoja’s GitHub-linked no-reply email. After creating an empty GitHub repository, the existing history can be pushed with:

```bash
git remote add origin https://github.com/emmanuelontariotech/battery-passport-ledger.git
git push -u origin main
```

No GitHub credentials are included.

## Dependencies and limitations

The application uses Flask, cryptography, qrcode, Waitress, and pytest. Inter and JetBrains Mono are bundled with their SIL Open Font License notices.

The prototype does not implement multiple validator nodes, consensus, secure key management, encrypted evidence storage, or production authentication. A valid chain shows that records have not changed and were signed by known demonstration keys; it does not establish that a real-world measurement was accurate.
