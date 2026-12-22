"""Run native image/PDF decoders outside the web worker, with bounded memory and time."""

import resource
import sys

from PIL import Image, ImageOps


def main(filename, page, limit):
    resource.setrlimit(resource.RLIMIT_CPU, (14, 15))
    cap = 1024**3
    resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    with open(filename, "rb") as src:
        pdf = src.read(5) == b"%PDF-"
    if pdf:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(filename)
        leaf = doc[page - 1]
        image = leaf.render(scale=min(5, limit / max(leaf.get_size()))).to_pil()
    else:
        Image.MAX_IMAGE_PIXELS = 85000000
        image = Image.open(filename, formats=("PNG", "JPEG", "WEBP", "TIFF", "PSD", "BMP", "GIF"))
        image.seek(page - 1)
        image.thumbnail((limit, limit))
        image = ImageOps.exif_transpose(image)
    if "A" in image.getbands() or "transparency" in image.info:
        layer = image.convert("RGBA")
        image = Image.new("RGB", layer.size, "white")
        image.paste(layer, mask=layer.getchannel("A"))
    image.convert("RGB").save(sys.stdout.buffer, format="JPEG", quality=86)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
