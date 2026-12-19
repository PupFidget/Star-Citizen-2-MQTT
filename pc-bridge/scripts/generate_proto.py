"""Generate Python protobuf and gRPC stubs from official CIG SDK sc.game.telemetry.v1 schemas."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_TYPES_IMPORT_RE = re.compile(
    r"^from\s+sc\.game\.telemetry\.v1\s+import\s+types_pb2\b",
    re.MULTILINE,
)
_API_IMPORT_RE = re.compile(
    r"^from\s+sc\.game\.telemetry\.v1\s+import\s+api_pb2\b",
    re.MULTILINE,
)
_RAW_IMPORT_TYPES_RE = re.compile(
    r"^import\s+sc\.game\.telemetry\.v1\.types_pb2\b",
    re.MULTILINE,
)
_RAW_IMPORT_API_RE = re.compile(
    r"^import\s+sc\.game\.telemetry\.v1\.api_pb2\b",
    re.MULTILINE,
)


def _ensure_package_inits(base_dir: Path, rel_parts: tuple[str, ...]) -> None:
    cur = base_dir
    for part in rel_parts:
        cur = cur / part
        cur.mkdir(parents=True, exist_ok=True)
        init_file = cur / "__init__.py"
        if not init_file.exists():
            init_file.write_text(
                '"""Generated protobuf package for sc.game.telemetry.v1."""\n',
                encoding="utf-8",
            )


def _rewrite_relative_imports(py_path: Path) -> None:
    src = py_path.read_text(encoding="utf-8")
    updated = _TYPES_IMPORT_RE.sub("from . import types_pb2", src)
    updated = _API_IMPORT_RE.sub("from . import api_pb2", updated)
    updated = _RAW_IMPORT_TYPES_RE.sub("from . import types_pb2", updated)
    updated = _RAW_IMPORT_API_RE.sub("from . import api_pb2", updated)
    if updated != src:
        py_path.write_text(updated, encoding="utf-8")


def generate_proto(
    proto_root: Path | None = None,
    output_dir: Path | None = None,
) -> list[Path]:
    """Run grpc_tools.protoc on official sc/game/telemetry/v1/{types,api}.proto."""
    script_dir = Path(__file__).resolve().parent
    bridge_root = script_dir.parent
    repo_root = bridge_root.parent

    include_root = proto_root or (repo_root / "proto")
    out_dir = output_dir or (bridge_root / "sc_bridge" / "proto_gen")

    types_proto = include_root / "sc" / "game" / "telemetry" / "v1" / "types.proto"
    api_proto = include_root / "sc" / "game" / "telemetry" / "v1" / "api.proto"

    for p in (types_proto, api_proto):
        if not p.is_file():
            raise FileNotFoundError(f"Official proto schema not found: {p}")

    out_dir.mkdir(parents=True, exist_ok=True)
    _ensure_package_inits(out_dir, ("sc", "game", "telemetry", "v1"))

    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{include_root}",
        f"--python_out={out_dir}",
        f"--grpc_python_out={out_dir}",
        str(types_proto),
        str(api_proto),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"protoc failed (exit {result.returncode}):\n"
            f"STDOUT: {result.stdout}\nSTDERR: {result.stderr}"
        )

    pkg_dir = out_dir / "sc" / "game" / "telemetry" / "v1"
    expected = [
        pkg_dir / "types_pb2.py",
        pkg_dir / "api_pb2.py",
        pkg_dir / "api_pb2_grpc.py",
    ]
    missing = [str(p) for p in expected if not p.is_file()]
    if missing:
        raise RuntimeError(f"Expected generated files missing: {', '.join(missing)}")

    # Ensure intra-package imports are relative so both repo and PyInstaller work cleanly.
    for py_file in pkg_dir.glob("*_pb2*.py"):
        _rewrite_relative_imports(py_file)

    return expected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--proto-root",
        type=Path,
        default=None,
        help="Root directory containing sc/game/telemetry/v1/{types,api}.proto",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output package directory (default: pc-bridge/sc_bridge/proto_gen)",
    )
    args = parser.parse_args(argv)

    generated = generate_proto(proto_root=args.proto_root, output_dir=args.out)
    for path in generated:
        print(f"Generated {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
