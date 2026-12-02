"""Generate multi-resolution app_icon.ico from assets/icon.png."""

import os
from PIL import Image


def create_app_icon(src_path: str = os.path.join("assets", "icon.png")) -> None:
    if not os.path.exists(src_path):
        raise FileNotFoundError(f"Source icon not found: {src_path}")

    img = Image.open(src_path).convert("RGBA")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    img.save("app_icon.ico", format="ICO", sizes=sizes)
    print("Generated app_icon.ico from", src_path)


if __name__ == "__main__":
    create_app_icon()
