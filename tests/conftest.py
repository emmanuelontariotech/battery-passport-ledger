import io

import pytest

from app import create_app
from app.services import PassportService


@pytest.fixture
def service(tmp_path):
    return PassportService(tmp_path / "data", seed_demo=False)


@pytest.fixture
def registered_battery(service):
    return service.register_battery(
        "northstar-battery",
        "BAT-TEST-001",
        "Test Pack 60",
        "LFP",
        60,
        "2026-01-15",
        b"original production certificate",
        "test://production/BAT-TEST-001/certificate.txt",
        "certificate.txt",
    )


@pytest.fixture
def app(tmp_path):
    return create_app(
        {"TESTING": True, "DATA_DIR": str(tmp_path / "api-data"), "SEED_DEMO": False}
    )


@pytest.fixture
def client(app):
    return app.test_client()


def register_through_api(client, battery_id="BAT-API-001", actor="northstar-battery"):
    return client.post(
        "/api/batteries",
        data={
            "actor_id": actor,
            "battery_id": battery_id,
            "model": "API Test Pack",
            "chemistry": "LFP",
            "nominal_capacity_kwh": "60",
            "manufacture_date": "2026-01-15",
            "evidence_reference": f"test://production/{battery_id}/certificate.txt",
            "document": (io.BytesIO(b"API production evidence"), "certificate.txt"),
        },
        content_type="multipart/form-data",
    )
