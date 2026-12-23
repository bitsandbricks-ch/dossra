"""Draw the small picture of a file for its result card: ``python -m dossra.thumbnail <pdf|image> <source> <target>``.

Runs as its own process (modules/files.py ``make_thumb``), so a broken file or a plan with a million lines can fail or
hang there without taking the server along. Writes a WebP, at most SIZE pixels wide and high.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps

SIZE = 336  # the card shows 112 pixels; sharp screens have two or three for each


def first_page(source: Path) -> Image.Image:
    page = pdfium.PdfDocument(source)[0]
    return page.render(scale=SIZE / max(page.get_size())).to_pil()


def photo(source: Path) -> Image.Image:
    image = Image.open(source)
    image.draft("RGB", (SIZE, SIZE))  # JPEG: read at a smaller size, much faster
    return ImageOps.exif_transpose(image)


def main(kind: str, source: str, target: str) -> None:
    image = first_page(Path(source)) if kind == "pdf" else photo(Path(source))
    image.thumbnail((SIZE, SIZE))
    # Transparent parts become white, like paper.
    image = image.convert("RGBA")
    paper = Image.new("RGBA", image.size, "white")
    Image.alpha_composite(paper, image).convert("RGB").save(target, "WEBP", quality=80)


if __name__ == "__main__":
    main(*sys.argv[1:])
