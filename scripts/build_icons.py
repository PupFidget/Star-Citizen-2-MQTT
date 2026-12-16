#!/usr/bin/env python3
"""Generate Windows multi-res .ico, Home Assistant App PNGs, and preview strips from SC2M SVGs."""

from __future__ import annotations

import argparse
import io
import struct
from pathlib import Path

import resvg_py
from PIL import Image, ImageDraw

ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
PREVIEW_SIZES = [16, 32, 64, 256]


def render_svg_png(svg_path: Path, width: int, height: int) -> Image.Image:
    svg_text = svg_path.read_text(encoding="utf-8")
    png_bytes = resvg_py.svg_to_bytes(
        svg_string=svg_text,
        width=width,
        height=height,
    )
    return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


def write_png_frames_ico(frames: list[Image.Image], output_ico: Path) -> None:
    """Write a multi-resolution ICO file preserving every exact frame (PNG-encoded entries)."""
    encoded_frames: list[tuple[int, int, bytes]] = []
    for img in frames:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        encoded_frames.append((img.width, img.height, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(encoded_frames))
    offset = 6 + (16 * len(encoded_frames))
    dir_entries = bytearray()
    payload = bytearray()

    for w, h, data in encoded_frames:
        wb = 0 if w >= 256 else w
        hb = 0 if h >= 256 else h
        dir_entries.extend(
            struct.pack("<BBBBHHII", wb, hb, 0, 0, 1, 32, len(data), offset)
        )
        payload.extend(data)
        offset += len(data)

    output_ico.parent.mkdir(parents=True, exist_ok=True)
    output_ico.write_bytes(header + bytes(dir_entries) + bytes(payload))


def build_preview_strip(frames_by_size: dict[int, Image.Image], preview_path: Path) -> None:
    """Render 16, 32, 64, and 256px icons on both Light and Dark panels for sharpness review."""
    pad = 24
    gap = 28
    row_height = 256 + 64
    panel_width = pad * 2 + sum(PREVIEW_SIZES) + gap * (len(PREVIEW_SIZES) - 1)
    canvas = Image.new("RGBA", (panel_width, row_height * 2), (0, 0, 0, 255))
    draw = ImageDraw.Draw(canvas)

    panels = [
        ("LIGHT BACKGROUND (#F3F4F6)", 0, (243, 244, 246, 255), (15, 23, 42, 255)),
        ("DARK BACKGROUND (#090D16)", row_height, (9, 13, 22, 255), (248, 250, 252, 255)),
    ]

    for label, y0, bg, fg in panels:
        draw.rectangle([0, y0, panel_width, y0 + row_height], fill=bg)
        draw.text((pad, y0 + 12), label, fill=fg)
        x = pad
        baseline_y = y0 + row_height - 28
        for sz in PREVIEW_SIZES:
            icon = frames_by_size[sz]
            iy = baseline_y - sz - 8
            canvas.alpha_composite(icon, (x, iy))
            draw.text((x, baseline_y), f"{sz}px", fill=fg)
            x += sz + gap

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(preview_path, format="PNG")


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Build SC2M raster icons from vector SVGs.")
    parser.add_argument(
        "--preview",
        type=Path,
        default=None,
        help="Optional path to write a Light/Dark multi-size preview strip PNG.",
    )
    args = parser.parse_args()

    icon_svg = repo_root / "assets" / "sc2m-icon.svg"
    logo_svg = repo_root / "assets" / "sc2m-logo.svg"
    ico_out = (
        repo_root
        / "windows-app"
        / "src"
        / "StarCitizenTelemetryBridge.App"
        / "Assets"
        / "app.ico"
    )
    ha_icon_out = repo_root / "ha-app" / "sc_telemetry" / "icon.png"
    ha_logo_out = repo_root / "ha-app" / "sc_telemetry" / "logo.png"

    frames_by_size = {sz: render_svg_png(icon_svg, sz, sz) for sz in ICO_SIZES}
    write_png_frames_ico([frames_by_size[sz] for sz in ICO_SIZES], ico_out)
    print(f"Wrote {ico_out} ({len(ICO_SIZES)} frames: {ICO_SIZES})")

    ha_icon_out.parent.mkdir(parents=True, exist_ok=True)
    frames_by_size[256].save(ha_icon_out, format="PNG")
    print(f"Wrote {ha_icon_out} (256x256)")

    logo_img = render_svg_png(logo_svg, 512, 160)
    logo_img.save(ha_logo_out, format="PNG")
    print(f"Wrote {ha_logo_out} (512x160)")

    if args.preview is not None:
        build_preview_strip(frames_by_size, args.preview)
        print(f"Wrote preview strip: {args.preview}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
