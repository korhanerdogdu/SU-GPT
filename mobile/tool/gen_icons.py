"""Generate the native launcher icons and launch images from the brand app icon.

Source: frontend/public/brand/advisu-icon-1024.png (inverse mark on the #081A33 tile, see
docs/design_system.md section 6). Run from the repository root:

    .venv/bin/python mobile/tool/gen_icons.py

Outputs
- iOS AppIcon: full-bleed and opaque (iOS applies its own mask; alpha is not allowed).
- Android legacy ic_launcher: the rounded tile as drawn for the web.
- Android adaptive icon (API 26+): night background colour + the full-bleed tile scaled to 60/108
  of the layer, so the mark stays inside the safe zone under every launcher mask.
- Launch images: the rounded tile on a night background (iOS storyboard, Android layer-list).
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "frontend" / "public" / "brand" / "advisu-icon-1024.png"
NIGHT = (8, 26, 51)  # #081A33, tokens.json color.night
IOS = ROOT / "mobile" / "ios" / "Runner" / "Assets.xcassets"
RES = ROOT / "mobile" / "android" / "app" / "src" / "main" / "res"
DENSITIES = {"mdpi": 1.0, "hdpi": 1.5, "xhdpi": 2.0, "xxhdpi": 3.0, "xxxhdpi": 4.0}
LAUNCH_POINTS = 120


def _resize(image: Image.Image, size: int) -> Image.Image:
    return image.resize((size, size), Image.LANCZOS)


def full_bleed(tile: Image.Image) -> Image.Image:
    """The tile flattened onto night: no transparent corners, no alpha channel."""

    ground = Image.new("RGB", tile.size, NIGHT)
    ground.paste(tile, mask=tile.getchannel("A"))
    return ground


def ios_app_icons(square: Image.Image) -> None:
    folder = IOS / "AppIcon.appiconset"
    contents = json.loads((folder / "Contents.json").read_text())
    for entry in contents["images"]:
        points = float(entry["size"].split("x")[0])
        scale = int(entry["scale"].rstrip("x"))
        _resize(square, round(points * scale)).save(folder / entry["filename"], optimize=True)


def ios_launch_image(tile: Image.Image) -> None:
    folder = IOS / "LaunchImage.imageset"
    for suffix, scale in (("", 1), ("@2x", 2), ("@3x", 3)):
        _resize(tile, LAUNCH_POINTS * scale).save(folder / f"LaunchImage{suffix}.png", optimize=True)


def android_icons(tile: Image.Image, square: Image.Image) -> None:
    for name, factor in DENSITIES.items():
        folder = RES / f"mipmap-{name}"
        folder.mkdir(exist_ok=True)
        _resize(tile, round(48 * factor)).save(folder / "ic_launcher.png", optimize=True)
        canvas_size = round(108 * factor)
        # 60 of 108 dp: the mark (80 % of the tile) then fits the 66 dp safe circle.
        visible = round(60 * factor)
        foreground = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        offset = (canvas_size - visible) // 2
        foreground.paste(_resize(square, visible).convert("RGBA"), (offset, offset))
        foreground.save(folder / "ic_launcher_foreground.png", optimize=True)
        _resize(tile, round(LAUNCH_POINTS * factor)).save(folder / "launch_image.png", optimize=True)


def main() -> None:
    tile = Image.open(SOURCE).convert("RGBA")
    square = full_bleed(tile)
    ios_app_icons(square)
    ios_launch_image(tile)
    android_icons(tile, square)
    print("icons written from", SOURCE.relative_to(ROOT))


if __name__ == "__main__":
    main()
