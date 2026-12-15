"""Generate Python protobuf and gRPC stubs from proto/sc_telemetry_v1.proto."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_IMPORT_PATTERN = re.compile(r"^import\s+sc_telemetry_v1_pb2\b", re.MULTILINE)


def generate_proto(
    proto_file: Path | None = None,
    output_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Run grpc_tools.protoc and rewrite relative gRPC imports."""
    script_dir = Path(__file__).resolve().parent
    bridge_root = script_dir.parent
    repo_root = bridge_root.parent

    proto_path = proto_file or (repo_root / "proto" / "sc_telemetry_v1.proto")
    out_dir = output_dir or (bridge_root / "sc_bridge" / "proto_gen")

    if not proto_path.is_file():
        raise FileNotFoundError(f"Proto schema not found: {proto_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    init_file = out_dir / "__init__.py"
    if not init_file.exists():
        init_file.write_text(
            '"""Generated protobuf and gRPC stubs for sc.game.telemetry.v1."""\n',
            encoding="utf-8",
        )

    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{proto_path.parent}",
        f"--python_out={out_dir}",
        f"--grpc_python_out={out_dir}",
        str(proto_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"protoc failed (exit {result.returncode}):\n"
            f"STDOUT: {result.stdout}\nSTDERR: {result.stderr}"
        )

    pb2_path = out_dir / "sc_telemetry_v1_pb2.py"
    grpc_path = out_dir / "sc_telemetry_v1_pb2_grpc.py"
    if not pb2_path.is_file() or not grpc_path.is_file():
        raise RuntimeError(
            f"Expected generated files missing in {out_dir}: "
            f"pb2={pb2_path.exists()}, grpc={grpc_path.exists()}"
        )

    grpc_src = grpc_path.read_text(encoding="utf-8")
    rewritten = _IMPORT_PATTERN.sub("from . import sc_telemetry_v1_pb2", grpc_src)
    if rewritten != grpc_src:
        grpc_path.write_text(rewritten, encoding="utf-8")

    return pb2_path, grpc_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proto", type=Path, default=None, help="Path to sc_telemetry_v1.proto")
    parser.add_argument("--out", type=Path, default=None, help="Output package directory")
    args = parser.parse_args(argv)

    pb2_path, grpc_path = generate_proto(proto_file=args.proto, output_dir=args.out)
    print(f"Generated {pb2_path}")
    print(f"Generated {grpc_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
