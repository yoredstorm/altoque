from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "public" / "icon-512.png"
RES = ROOT / "android" / "app" / "src" / "main" / "res"
BG = (18, 16, 14, 255)

LAUNCHER = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
FOREGROUND = {
    "mipmap-mdpi": 108,
    "mipmap-hdpi": 162,
    "mipmap-xhdpi": 216,
    "mipmap-xxhdpi": 324,
    "mipmap-xxxhdpi": 432,
}
SPLASH = {
    "drawable": (480, 800),
    "drawable-port-mdpi": (320, 480),
    "drawable-port-hdpi": (480, 800),
    "drawable-port-xhdpi": (720, 1280),
    "drawable-port-xxhdpi": (960, 1600),
    "drawable-port-xxxhdpi": (1280, 1920),
    "drawable-land-mdpi": (480, 320),
    "drawable-land-hdpi": (800, 480),
    "drawable-land-xhdpi": (1280, 720),
    "drawable-land-xxhdpi": (1600, 960),
    "drawable-land-xxxhdpi": (1920, 1280),
}


def fit(image: Image.Image, size: int, pad_ratio: float = 0.0) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), BG)
    inner = int(size * (1 - pad_ratio * 2))
    logo = image.resize((inner, inner), Image.Resampling.LANCZOS)
    offset = (size - inner) // 2
    canvas.paste(logo, (offset, offset), logo)
    return canvas


def splash(image: Image.Image, width: int, height: int) -> Image.Image:
    canvas = Image.new("RGBA", (width, height), BG)
    side = int(min(width, height) * 0.28)
    logo = image.resize((side, side), Image.Resampling.LANCZOS)
    canvas.paste(logo, ((width - side) // 2, (height - side) // 2), logo)
    return canvas


def main() -> None:
    source = Image.open(SOURCE).convert("RGBA")
    for folder, size in LAUNCHER.items():
        target = RES / folder
        target.mkdir(parents=True, exist_ok=True)
        icon = fit(source, size)
        icon.save(target / "ic_launcher.png")
        icon.save(target / "ic_launcher_round.png")
    for folder, size in FOREGROUND.items():
        target = RES / folder
        target.mkdir(parents=True, exist_ok=True)
        fit(source, size, pad_ratio=0.18).save(target / "ic_launcher_foreground.png")
    for folder, size in SPLASH.items():
        target = RES / folder
        target.mkdir(parents=True, exist_ok=True)
        splash(source, *size).save(target / "splash.png")


if __name__ == "__main__":
    main()
