# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir spec for sc-bridge-worker.exe (UPX disabled per security-hardening)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

spec_dir = Path(SPECPATH).resolve()
repo_root = spec_dir.parent

datas = [
    (str(repo_root / "shared" / "contract" / "*.json"), "shared/contract"),
]
datas += collect_data_files("grpc")

hiddenimports = [
    "sc_bridge",
    "sc_bridge.allowlist",
    "sc_bridge.auth",
    "sc_bridge.capability",
    "sc_bridge.cli",
    "sc_bridge.contract_latch",
    "sc_bridge.discovery",
    "sc_bridge.grpc_client",
    "sc_bridge.ipc",
    "sc_bridge.mock_source",
    "sc_bridge.mqtt_transport",
    "sc_bridge.normalizer",
    "sc_bridge.privacy",
    "sc_bridge.proto_gen",
    "sc_bridge.proto_gen.sc",
    "sc_bridge.proto_gen.sc.game",
    "sc_bridge.proto_gen.sc.game.telemetry",
    "sc_bridge.proto_gen.sc.game.telemetry.v1",
    "sc_bridge.proto_gen.sc.game.telemetry.v1.types_pb2",
    "sc_bridge.proto_gen.sc.game.telemetry.v1.api_pb2",
    "sc_bridge.proto_gen.sc.game.telemetry.v1.api_pb2_grpc",
    "sc_bridge.recorder",
    "sc_bridge.throttler",
    "sc_bridge.ws_transport",
    "grpc",
    "grpc._cython.cygrpc",
    "google.protobuf.json_format",
    "google.protobuf.timestamp_pb2",
    "paho.mqtt.client",
    "paho.mqtt.enums",
]
hiddenimports += collect_submodules("websockets")

a = Analysis(
    [str(spec_dir / "sc_bridge" / "worker_entry.py")],
    pathex=[str(spec_dir)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "jsonschema",
        "jsonschema_specifications",
        "referencing",
        "rpds",
        "attrs",
        "pip",
        "setuptools",
        "pkg_resources",
        "pygments",
        "rich",
        "grpc_tools",
        "tkinter",
        "unittest",
        "test",
        "pytest",
        "sqlite3",
        "pydoc",
        "doctest",
        "lib2to3",
        "ensurepip",
        "venv",
        "xmlrpc",
        "pdb",
        "bdb",
        "difflib",
        "turtle",
        "turtledemo",
        "idlelib",
        "curses",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sc-bridge-worker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="sc-bridge-worker",
)
