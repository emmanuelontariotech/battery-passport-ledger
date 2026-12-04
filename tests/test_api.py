import io

from conftest import register_through_api


def test_health_and_browser_security_headers(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["chain_valid"] is True
    page = client.get("/")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert page.headers["X-Frame-Options"] == "DENY"


def test_api_registration_and_duplicate_response(client):
    created = register_through_api(client)
    assert created.status_code == 201
    passport = created.get_json()
    assert passport["battery"]["battery_id"] == "BAT-API-001"
    assert passport["events"][0]["verification_status"] == "VERIFIED"

    duplicate = register_through_api(client)
    assert duplicate.status_code == 409
    assert duplicate.get_json()["code"] == "DUPLICATE_BATTERY_ID"


def test_api_rejects_unauthorized_registration_without_creating_block(client):
    response = register_through_api(client, actor="revolt-service")
    assert response.status_code == 403
    assert response.get_json()["code"] == "ROLE_NOT_AUTHORIZED"
    overview = client.get("/api/overview").get_json()
    assert overview["status"]["event_count"] == 0
    assert overview["status"]["block_count"] == 1


def test_api_requires_evidence_document(client):
    response = client.post(
        "/api/batteries",
        data={"actor_id": "northstar-battery", "battery_id": "BAT-NO-DOC"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["code"] == "DOCUMENT_REQUIRED"


def test_document_verification_endpoint_detects_change(client):
    created = register_through_api(client).get_json()
    event_id = created["events"][0]["event_id"]
    original = client.post(
        "/api/batteries/BAT-API-001/verify",
        data={"event_id": event_id, "document": (io.BytesIO(b"API production evidence"), "certificate.txt")},
        content_type="multipart/form-data",
    )
    altered = client.post(
        "/api/batteries/BAT-API-001/verify",
        data={"event_id": event_id, "document": (io.BytesIO(b"API production evidence changed"), "certificate.txt")},
        content_type="multipart/form-data",
    )
    assert original.get_json()["matches"] is True
    assert altered.status_code == 200
    assert altered.get_json()["matches"] is False


def test_qr_code_and_block_explorer_endpoints(client):
    register_through_api(client)
    qr = client.get("/api/batteries/BAT-API-001/qr.svg")
    assert qr.status_code == 200
    assert qr.mimetype == "image/svg+xml"
    assert b"<svg" in qr.data

    response = client.get("/api/blocks")
    blocks = response.get_json()["blocks"]
    assert response.status_code == 200
    assert blocks[0]["index"] == 1
    assert blocks[-1]["index"] == 0
    assert blocks[0]["events"][0]["battery_id"] == "BAT-API-001"


def test_unknown_passport_returns_structured_404(client):
    response = client.get("/api/batteries/DOES-NOT-EXIST")
    assert response.status_code == 404
    assert response.get_json()["code"] == "BATTERY_NOT_FOUND"
