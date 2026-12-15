"""Tests verifying parity between shared/contract/* and vendored ha-app contract files."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SHARED_CONTRACT_DIR = REPO_ROOT / "shared" / "contract"
APP_DIR = REPO_ROOT / "ha-app" / "sc_telemetry"
APP_CONTRACT_DIR = APP_DIR / "app" / "contract"


def test_schema_parity() -> None:
    shared_schema = SHARED_CONTRACT_DIR / "sc_telemetry_contract.schema.json"
    vendored_schema = APP_CONTRACT_DIR / "sc_telemetry_contract.schema.json"

    assert shared_schema.is_file(), f"Missing {shared_schema}"
    assert vendored_schema.is_file(), f"Missing {vendored_schema}"

    assert json.loads(shared_schema.read_text(encoding="utf-8")) == json.loads(
        vendored_schema.read_text(encoding="utf-8")
    )


def test_allowlist_parity() -> None:
    shared_allowlist = SHARED_CONTRACT_DIR / "actions_allowlist.json"
    vendored_allowlist = APP_CONTRACT_DIR / "actions_allowlist.json"

    assert shared_allowlist.is_file(), f"Missing {shared_allowlist}"
    assert vendored_allowlist.is_file(), f"Missing {vendored_allowlist}"

    assert json.loads(shared_allowlist.read_text(encoding="utf-8")) == json.loads(
        vendored_allowlist.read_text(encoding="utf-8")
    )


def test_entity_catalog_parity_and_alignment() -> None:
    shared_catalog = SHARED_CONTRACT_DIR / "entity_catalog.json"
    vendored_catalog = APP_CONTRACT_DIR / "entity_catalog.json"

    assert shared_catalog.is_file(), f"Missing {shared_catalog}"
    assert vendored_catalog.is_file(), f"Missing {vendored_catalog}"

    catalog_data = json.loads(shared_catalog.read_text(encoding="utf-8"))
    assert catalog_data == json.loads(vendored_catalog.read_text(encoding="utf-8"))

    from app.discovery import build_discovery_configs  # noqa: E402

    discovery_entities = build_discovery_configs()
    catalog_entities = catalog_data["entities"]
    assert len(catalog_entities) == len(discovery_entities) == 125

    by_eid_catalog = {e["entity_id"]: e for e in catalog_entities}
    by_eid_discovery = {e.entity_id: e for e in discovery_entities}
    assert set(by_eid_catalog.keys()) == set(by_eid_discovery.keys())

    for eid, disc in by_eid_discovery.items():
        cat = by_eid_catalog[eid]
        assert cat["domain"] == disc.domain
        assert cat["default_entity_id"] == disc.payload["default_entity_id"]
        assert cat["name"] == disc.payload["name"]
        expected_dev = "active_ship" if disc.payload["device"]["identifiers"][0] == "sc_telemetry_active_ship" else "pilot"
        assert cat["device"] == expected_dev


def test_runtime_requirements_exclude_heavy_schema_deps() -> None:
    req_text = (APP_DIR / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "jsonschema" not in req_text
    assert "rpds-py" not in req_text
    assert "aiohttp" in req_text
    assert "paho-mqtt" in req_text
    assert "pyyaml" in req_text
