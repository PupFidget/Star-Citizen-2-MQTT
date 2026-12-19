"""Star Citizen 5.0 LIVE telemetry passphrase validation and gRPC auth metadata."""

from __future__ import annotations

PASSPHRASE_MAX: int = 128
AUTH_RETRY_GAP_SECONDS: float = 1.0
PASSPHRASE_HINT: str = (
    "Wrong or missing Game Telemetry Passphrase. Copy it from "
    "Options > Comms, FOIP, VR & Head Tracking in Star Citizen."
)


class PassphraseError(ValueError):
    """Raised when a pasted telemetry passphrase fails official SDK validation rules."""


def parse_passphrase(raw: str | None) -> str | None:
    """Validate and trim a Star Citizen telemetry passphrase.

    Mirrors cig-oss/starcitizen-sdk sc-telemetry-client/src/auth.rs:
    - Trims leading/trailing whitespace.
    - Empty result returns None (no authorization header sent).
    - Rejects non-printable ASCII (outside 0x20..=0x7E).
    - Rejects UTF-8 byte length > 128.
    """
    if raw is None:
        return None
    trimmed = str(raw).strip()
    if not trimmed:
        return None
    encoded = trimmed.encode("utf-8", errors="strict")
    if not all(0x20 <= b <= 0x7E for b in encoded):
        raise PassphraseError("The passphrase may contain only printable ASCII characters.")
    if len(encoded) > PASSPHRASE_MAX:
        raise PassphraseError(f"The passphrase is longer than {PASSPHRASE_MAX} characters.")
    return trimmed


def build_auth_metadata(passphrase: str | None) -> tuple[tuple[str, str], ...]:
    """Build gRPC metadata tuple carrying case-sensitive 'authorization: Bearer <passphrase>'."""
    cleaned = parse_passphrase(passphrase)
    if not cleaned:
        return ()
    return (("authorization", f"Bearer {cleaned}"),)
