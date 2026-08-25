#!/usr/bin/env python3
"""Create printable QR label sheets from a CSV export.

CSV columns: batch_id, jar_id, strain, inoculation_date, transfer_date.
The QR code contains only base_url + opaque record ID.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import qrcode
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


@dataclass(frozen=True)
class Label:
    batch_id: str
    jar_id: str
    strain: str
    inoculation_date: str
    transfer_date: str

    @property
    def record_id(self) -> str:
        return self.jar_id or self.batch_id


def load_labels(csv_path: Path) -> list[Label]:
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        rows = csv.DictReader(handle)
        required = {"batch_id", "jar_id", "strain", "inoculation_date", "transfer_date"}
        missing = required - set(rows.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing))}")
        return [Label(*(row.get(field, "").strip() for field in required_order())) for row in rows]


def required_order() -> tuple[str, ...]:
    return ("batch_id", "jar_id", "strain", "inoculation_date", "transfer_date")


def qr_image(base_url: str, record_id: str, size: int = 420) -> Image.Image:
    payload = f"{base_url.rstrip('/')}/{quote(record_id, safe='-_.')}"
    code = qrcode.QRCode(version=None, box_size=10, border=3)
    code.add_data(payload)
    code.make(fit=True)
    return code.make_image(fill_color="black", back_color="white").convert("RGB").resize((size, size))


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def make_label(label: Label, base_url: str, width: int = 900, height: int = 650) -> Image.Image:
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    qr = qr_image(base_url, label.record_id, 420)
    image.paste(qr, (35, 35))
    title = font(38, bold=True)
    body = font(27)
    draw.text((490, 55), label.batch_id, fill="black", font=title)
    draw.text((490, 115), label.jar_id or "Batch label", fill="black", font=body)
    draw.text((490, 180), f"Strain: {label.strain or '________'}", fill="black", font=body)
    draw.text((490, 235), f"Inoculated: {label.inoculation_date or '________'}", fill="black", font=body)
    draw.text((490, 290), f"Transfer: {label.transfer_date or '________'}", fill="black", font=body)
    draw.text((490, 390), "Operator initials: ______", fill="black", font=body)
    draw.line((490, 450, 850, 450), fill="black", width=2)
    return image


def write_outputs(labels: list[Label], base_url: str, output: Path) -> None:
    columns, rows = 2, 4
    label_w, label_h = 900, 650
    sheet_w, sheet_h = label_w * columns, label_h * rows
    sheet = Image.new("RGB", (sheet_w, sheet_h), "white")
    for index, label in enumerate(labels):
        sheet.paste(make_label(label, base_url), ((index % columns) * label_w, (index // columns) * label_h))
    png_path = output.with_suffix(".png")
    sheet.save(png_path, dpi=(150, 150))

    page_w, page_h = letter
    pdf = canvas.Canvas(str(output.with_suffix(".pdf")), pagesize=letter)
    for index, label in enumerate(labels):
        if index and index % (columns * rows) == 0:
            pdf.showPage()
        position = index % (columns * rows)
        column, row = position % columns, position // columns
        x = column * page_w / columns
        y = page_h - (row + 1) * page_h / rows
        pdf.drawImage(ImageReader(make_label(label, base_url)), x, y, width=page_w / columns, height=page_h / rows)
    pdf.save()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--base-url", required=True, help="Local URL ending before the opaque record ID")
    parser.add_argument("--output", type=Path, default=Path("cultivation-labels"))
    args = parser.parse_args()
    labels = load_labels(args.csv)
    if not labels:
        raise SystemExit("CSV contains no labels")
    write_outputs(labels, args.base_url, args.output)
    print(f"Wrote {len(labels)} labels to {args.output.with_suffix('.pdf')} and {args.output.with_suffix('.png')}")


if __name__ == "__main__":
    main()
