"""JSON and document-hashing API for the single-page interface."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from .errors import PassportError
from .permissions import EVENT_LABELS, ROLE_LABELS
from .services import PassportService

api = Blueprint("api", __name__, url_prefix="/api")


def service() -> PassportService:
    return current_app.extensions["passport_service"]


def uploaded_document() -> tuple[bytes, str]:
    upload = request.files.get("document")
    if upload is None or not upload.filename:
        raise PassportError(
            "Choose an evidence document.", 400, "DOCUMENT_REQUIRED"
        )
    return upload.read(), Path(upload.filename).name


@api.get("/overview")
def overview():
    status = service().chain_status()
    blocks = service().block_list()
    return jsonify(
        {
            "status": status,
            "batteries": service().battery_list(),
            "participants": service().participant_list(),
            "recent_blocks": blocks[:7],
            "role_labels": ROLE_LABELS,
            "event_labels": EVENT_LABELS,
        }
    )


@api.get("/batteries/<battery_id>")
def passport(battery_id):
    return jsonify(service().passport(battery_id))


@api.post("/batteries")
def register_battery():
    document, filename = uploaded_document()
    form = request.form
    result = service().register_battery(
        actor_id=form.get("actor_id", ""),
        battery_id=form.get("battery_id", ""),
        model=form.get("model", ""),
        chemistry=form.get("chemistry", ""),
        nominal_capacity_kwh=form.get("nominal_capacity_kwh", ""),
        manufacture_date=form.get("manufacture_date", ""),
        document=document,
        evidence_reference=form.get("evidence_reference", ""),
        evidence_filename=filename,
    )
    return jsonify(result), 201


@api.post("/batteries/<battery_id>/events")
def submit_event(battery_id):
    document, filename = uploaded_document()
    form = request.form
    details = {}
    for key in (
        "new_custodian_id",
        "notes",
        "asset_reference",
        "recommendation",
        "application",
        "reason",
    ):
        if form.get(key, "").strip():
            details[key] = form[key].strip()
    if form.get("state_of_health_percent", "").strip():
        try:
            value = float(form["state_of_health_percent"])
            if not 0 <= value <= 100:
                raise ValueError
            details["state_of_health_percent"] = value
        except ValueError:
            raise PassportError(
                "State of health must be a number between 0 and 100."
            ) from None

    result = service().submit_event(
        actor_id=form.get("actor_id", ""),
        battery_id=form.get("battery_id", battery_id),
        path_battery_id=battery_id,
        event_type=form.get("event_type", ""),
        document=document,
        evidence_reference=form.get("evidence_reference", ""),
        details=details,
        corrects_event_id=form.get("corrects_event_id") or None,
        evidence_filename=filename,
    )
    return jsonify(result), 201


@api.post("/batteries/<battery_id>/verify")
def verify_document(battery_id):
    document, _ = uploaded_document()
    result = service().verify_document(
        battery_id, request.form.get("event_id", ""), document
    )
    return jsonify(result)


@api.get("/batteries/<battery_id>/qr.svg")
def battery_qr(battery_id):
    svg = service().qr_svg(battery_id, request.host_url)
    return current_app.response_class(svg, mimetype="image/svg+xml")


@api.get("/blocks")
def blocks():
    return jsonify({"blocks": service().block_list()})


@api.get("/validate")
def validate():
    return jsonify(service().chain_status())
