"""Role permissions and lifecycle-aware smart-contract-style rules."""

from __future__ import annotations

from .errors import PassportError
from .models import Battery, Participant

ROLE_LABELS = {
    "MANUFACTURER": "Battery manufacturer",
    "VEHICLE_MANUFACTURER": "Vehicle manufacturer",
    "FLEET_OPERATOR": "Fleet operator",
    "SERVICE_PROVIDER": "Service provider",
    "RECYCLER": "Recycler / second-life operator",
    "AUDITOR": "Independent auditor",
    "PUBLIC_VIEWER": "Public viewer",
    "VALIDATOR": "Consortium validator",
}

EVENT_LABELS = {
    "REGISTERED": "Battery registered",
    "INSTALLED": "Installed in vehicle",
    "SERVICED": "Service / inspection",
    "TRANSFERRED": "Custody transferred",
    "RETIRED": "Retired from vehicle",
    "CONDITION_REPORTED": "Condition assessed",
    "REPURPOSED": "Repurposed for second life",
    "RECYCLED": "Recycled",
    "CORRECTED": "Correction appended",
}

# event type: (authorized role, valid source states, resulting state)
EVENT_RULES = {
    "INSTALLED": ("VEHICLE_MANUFACTURER", {"REGISTERED"}, "INSTALLED"),
    "SERVICED": ("SERVICE_PROVIDER", {"INSTALLED", "REPURPOSED"}, None),
    "RETIRED": ("FLEET_OPERATOR", {"INSTALLED"}, "RETIRED"),
    "CONDITION_REPORTED": (
        "AUDITOR",
        {"INSTALLED", "RETIRED", "REPURPOSED"},
        None,
    ),
    "REPURPOSED": ("RECYCLER", {"RETIRED"}, "REPURPOSED"),
    "RECYCLED": ("RECYCLER", {"RETIRED", "REPURPOSED"}, "RECYCLED"),
}


def validate_event_rule(
    actor: Participant,
    battery: Battery,
    event_type: str,
    details: dict,
) -> str:
    """Return the next lifecycle state or raise a descriptive domain error."""
    if not actor.active or actor.role in {"PUBLIC_VIEWER", "VALIDATOR"}:
        raise PassportError(
            "This account has read-only or non-signing permissions.",
            403,
            "ROLE_NOT_AUTHORIZED",
        )

    if event_type == "TRANSFERRED":
        if battery.lifecycle_state == "RECYCLED":
            raise PassportError(
                "A recycled battery is a terminal record and cannot be transferred.",
                409,
                "INVALID_LIFECYCLE_TRANSITION",
            )
        if actor.organization_id != battery.current_custodian_id:
            raise PassportError(
                "Only the current custodian can transfer this battery.",
                403,
                "CUSTODY_REQUIRED",
            )
        target = details.get("new_custodian_id")
        if not target:
            raise PassportError(
                "Select the organization receiving custody.",
                400,
                "CUSTODY_TARGET_REQUIRED",
            )
        if target == battery.current_custodian_id:
            raise PassportError(
                "The receiving organization must differ from the current custodian.",
                409,
                "IDENTICAL_CUSTODY_IDS",
            )
        return battery.lifecycle_state

    rule = EVENT_RULES.get(event_type)
    if rule is None:
        raise PassportError(
            "Unsupported lifecycle event type.", 400, "UNKNOWN_EVENT_TYPE"
        )
    required_role, valid_states, next_state = rule
    if actor.role != required_role:
        raise PassportError(
            f"{EVENT_LABELS[event_type]} requires the {ROLE_LABELS[required_role]} role.",
            403,
            "ROLE_NOT_AUTHORIZED",
        )
    if battery.lifecycle_state not in valid_states:
        allowed = ", ".join(sorted(valid_states))
        raise PassportError(
            f"{EVENT_LABELS[event_type]} is invalid while the battery is "
            f"{battery.lifecycle_state}. Allowed current state: {allowed}.",
            409,
            "INVALID_LIFECYCLE_TRANSITION",
        )
    if event_type == "INSTALLED" and actor.organization_id != battery.current_custodian_id:
        raise PassportError(
            "The vehicle manufacturer must hold custody before installation.",
            403,
            "CUSTODY_REQUIRED",
        )
    if event_type in {"REPURPOSED", "RECYCLED"} and actor.organization_id != battery.current_custodian_id:
        raise PassportError(
            "The recycler must hold custody before recording treatment.",
            403,
            "CUSTODY_REQUIRED",
        )
    return next_state or battery.lifecycle_state
