"""Generate the original LocalVoice app icon (PNG + ICO).

Run with Pillow installed: python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def build(size: int = 256) -> Image.Image:
    scale = size / 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Vertical gradient inside a rounded square.
    top = (12, 20, 29)
    bottom = (20, 40, 63)
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=int(58 * scale), fill=255
    )
    gradient = Image.new("RGBA", (size, size))
    gradient_draw = ImageDraw.Draw(gradient)
    for y in range(size):
        ratio = y / max(1, size - 1)
        color = tuple(
            int(top[index] + (bottom[index] - top[index]) * ratio) for index in range(3)
        )
        gradient_draw.line((0, y, size, y), fill=(*color, 255))
    image.alpha_composite(Image.composite(gradient, Image.new("RGBA", (size, size)), mask))
    draw = ImageDraw.Draw(image)

    # Subtle inner border.
    draw.rounded_rectangle(
        (3 * scale, 3 * scale, size - 3 * scale, size - 3 * scale),
        radius=int(55 * scale),
        outline=(43, 63, 86, 255),
        width=max(1, int(2 * scale)),
    )

    center = (size / 2, size / 2)
    radius = 72 * scale
    draw.ellipse(
        (
            center[0] - radius,
            center[1] - radius,
            center[0] + radius,
            center[1] + radius,
        ),
        fill=(47, 111, 237, 255),
    )

    white = (255, 255, 255, 255)
    # Microphone capsule.
    capsule_width = 30 * scale
    capsule_height = 54 * scale
    left = center[0] - capsule_width / 2
    top_y = center[1] - 38 * scale
    draw.rounded_rectangle(
        (left, top_y, left + capsule_width, top_y + capsule_height),
        radius=int(15 * scale),
        fill=white,
    )
    # Cradle arc.
    arc_box = (
        center[0] - 38 * scale,
        center[1] - 28 * scale,
        center[0] + 38 * scale,
        center[1] + 35 * scale,
    )
    draw.arc(arc_box, start=15, end=165, fill=white, width=max(2, int(7 * scale)))
    # Stem and base.
    draw.rounded_rectangle(
        (
            center[0] - 3 * scale,
            center[1] + 30 * scale,
            center[0] + 3 * scale,
            center[1] + 52 * scale,
        ),
        radius=int(3 * scale),
        fill=white,
    )
    draw.rounded_rectangle(
        (
            center[0] - 18 * scale,
            center[1] + 49 * scale,
            center[0] + 18 * scale,
            center[1] + 56 * scale,
        ),
        radius=int(3.5 * scale),
        fill=white,
    )
    return image


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    assets = root / "src" / "localvoice" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    image = build(256)
    image.save(assets / "localvoice.png")
    image.save(
        assets / "localvoice.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Wrote {assets / 'localvoice.png'}")
    print(f"Wrote {assets / 'localvoice.ico'}")


if __name__ == "__main__":
    main()
