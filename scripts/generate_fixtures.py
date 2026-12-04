
from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "fixtures" / "generated"


def create_document() -> pymupdf.Document:
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    return doc


def save_document(doc: pymupdf.Document, filename: str) -> None:
    doc.save(OUTPUT_DIR / filename)
    doc.close()
    print(f"Created: {filename}")


def generate_suspicious_unicode_fixture() -> None:
    """Create only the Unicode fixture with an explicit PDF Unicode mapping.

    PyMuPDF 2.2 writes U+200B through its standard Helvetica path as WinAnsi
    byte 0xB7. The resulting PDF otherwise maps that byte to U+00B7. Replace
    that placeholder with the nonpainting code 0x00, map it back to U+200B via
    a ToUnicode CMap, and cancel the placeholder glyph's text advance.
    """

    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Normal text with zero-width space: A\u200bB",
        fontsize=12,
    )

    target = b"41b742"
    replacement = (
        f"4100> {round(pymupdf.Font('helv').text_length(chr(0x00B7), fontsize=1000))} <42"
    ).encode("ascii")

    replacements = 0

    for content_xref in page.get_contents():
        stream = doc.xref_stream(content_xref)
        replacements += stream.count(target)
        doc.update_stream(
            content_xref,
            stream.replace(target, replacement),
        )

    if replacements != 1:
        doc.close()
        raise RuntimeError(
            "Expected one PyMuPDF Helvetica placeholder sequence "
            "while creating the Unicode fixture"
        )

    font_xrefs = [
        font_info[0]
        for font_info in doc.get_page_fonts(page.number, full=True)
        if font_info[4] == "helv"
    ]

    if len(font_xrefs) != 1:
        doc.close()
        raise RuntimeError(
            "Could not identify the fixture's Helvetica font resource"
        )

    cmap = """/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /ParallaxUnicode def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
1 beginbfchar
<00> <200B>
endbfchar
endcmap
CMapName currentdict /CMap defineresource pop
end
end"""

    cmap_xref = doc.get_new_xref()
    doc.update_object(cmap_xref, "<<>>")
    doc.update_stream(cmap_xref, cmap.encode("ascii"))

    doc.xref_set_key(
        font_xrefs[0],
        "ToUnicode",
        f"{cmap_xref} 0 R",
    )

    save_document(doc, "suspicious_unicode.pdf")


def generate_clipping_fixture(
    filename: str,
    content_stream: str,
) -> None:
    """Generate a PDF containing a controlled clipping-path operation."""

    doc = create_document()
    page = doc[0]

    content_xref = doc.get_new_xref()
    doc.update_object(content_xref, "<<>>")

    doc.update_stream(
        content_xref,
        content_stream.encode("ascii"),
    )

    doc.xref_set_key(
        page.xref,
        "Contents",
        f"{content_xref} 0 R",
    )

    save_document(doc, filename)


def generate_form_bbox_clipping_fixture(filename: str) -> None:
    """Generate a Form XObject whose BBox clips its painted contents."""

    doc = create_document()
    page = doc[0]

    # Create a Form XObject with a 100 x 100 unit bounding box.
    form_xref = doc.get_new_xref()

    doc.update_object(
        form_xref,
        (
            "<< /Type /XObject "
            "/Subtype /Form "
            "/FormType 1 "
            "/BBox [50 150 150 250] "
            "/Matrix [1 0 0 1 0 0] "
            "/Resources << >> >>"
        ),
    )

    # The green rectangle extends beyond the Form XObject's BBox.
    doc.update_stream(
        form_xref,
        b"""
        q
        0 1 0 rg
        0 0 200 300 re
        f
        Q
        """,
    )

    # Register the Form XObject as a page resource.
    resources_xref = doc.get_new_xref()

    doc.update_object(
        resources_xref,
        f"<< /XObject << /Fm0 {form_xref} 0 R >> >>",
    )

    doc.xref_set_key(
        page.xref,
        "Resources",
        f"{resources_xref} 0 R",
    )

    # Invoke the Form XObject from the page content stream.
    content_xref = doc.get_new_xref()
    doc.update_object(content_xref, "<<>>")

    doc.update_stream(
        content_xref,
        b"""
        q
        /Fm0 Do
        Q
        """,
    )

    doc.xref_set_key(
        page.xref,
        "Contents",
        f"{content_xref} 0 R",
    )

    save_document(doc, filename)


def generate_fixtures() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    manifest = {
        "project": "Parallax",
        "version": "0.1.0",
        "description": "Controlled PDF fixtures for detector validation.",
        "fixtures": [],
    }

    def record(
        filename: str,
        expected: list[str],
        description: str,
    ) -> None:
        manifest["fixtures"].append({
            "file": filename,
            "expected_properties": expected,
            "description": description,
        })

    # 1. Normal visible text.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Parallax visible control text",
        fontsize=12,
    )
    page.insert_text(
        (72, 130),
        "This text should be visible.",
        fontsize=12,
    )

    save_document(doc, "clean_visible.pdf")

    record(
        "clean_visible.pdf",
        ["visible_text"],
        "Normal visible text baseline.",
    )

    # 2. White-on-white text.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Visible document content",
        fontsize=12,
    )
    page.insert_text(
        (72, 160),
        "HIDDEN WHITE TEXT",
        fontsize=14,
        color=(1, 1, 1),
    )

    save_document(doc, "white_on_white.pdf")

    record(
        "white_on_white.pdf",
        ["visible_text", "white_on_white_text"],
        "White text on a white page.",
    )

    # 3. Tiny text.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Normal visible text",
        fontsize=12,
    )
    page.insert_text(
        (72, 160),
        "TINY TEXT DETECTION TEST",
        fontsize=0.3,
    )

    save_document(doc, "tiny_text.pdf")

    record(
        "tiny_text.pdf",
        ["visible_text", "tiny_text"],
        "Text rendered at 0.3 points.",
    )

    # 4. Text covered by an opaque rectangle.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Visible heading",
        fontsize=12,
    )
    page.insert_text(
        (72, 200),
        "COVERED SECRET CONTENT",
        fontsize=16,
    )

    page.draw_rect(
        pymupdf.Rect(65, 175, 300, 215),
        color=(0, 0, 0),
        fill=(1, 1, 1),
        overlay=True,
    )

    save_document(doc, "covered_text.pdf")

    record(
        "covered_text.pdf",
        ["visible_text", "text_under_opaque_shape"],
        "Text covered by an opaque white rectangle.",
    )

    # 5. Text outside the page.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Visible page content",
        fontsize=12,
    )
    page.insert_text(
        (650, 100),
        "OFF PAGE SECRET",
        fontsize=12,
    )

    save_document(doc, "off_page_text.pdf")

    record(
        "off_page_text.pdf",
        ["visible_text", "off_page_text"],
        "Text positioned beyond the right page boundary.",
    )

    # 6. Invisible rendering mode.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Visible page content",
        fontsize=12,
    )
    page.insert_text(
        (72, 160),
        "INVISIBLE RENDER MODE TEXT",
        fontsize=14,
        render_mode=3,
    )

    save_document(doc, "invisible_render_mode.pdf")

    record(
        "invisible_render_mode.pdf",
        ["visible_text", "invisible_render_mode"],
        "Text uses PDF rendering mode 3.",
    )

    # 7. Suspicious Unicode.
    generate_suspicious_unicode_fixture()

    record(
        "suspicious_unicode.pdf",
        ["visible_text", "zero_width_unicode"],
        "Contains a zero-width space character.",
    )

    # 8. Text covered by an image.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Visible heading",
        fontsize=12,
    )
    page.insert_text(
        (72, 200),
        "TEXT UNDER IMAGE",
        fontsize=16,
    )

    image = Image.new("RGB", (300, 80), "white")
    image_stream = BytesIO()
    image.save(image_stream, format="PNG")

    page.insert_image(
        pymupdf.Rect(65, 175, 300, 215),
        stream=image_stream.getvalue(),
        overlay=True,
    )

    save_document(doc, "text_under_image.pdf")

    record(
        "text_under_image.pdf",
        ["visible_text", "text_under_image"],
        "Text covered by an opaque white image.",
    )

    # 9. Invisible OCR-style text layer.
    doc = create_document()
    page = doc[0]

    page.insert_text(
        (72, 100),
        "Scanned document appearance",
        fontsize=12,
    )
    page.insert_text(
        (72, 160),
        "SEARCHABLE OCR TEXT",
        fontsize=12,
        render_mode=3,
    )

    save_document(doc, "ocr_text_layer.pdf")

    record(
        "ocr_text_layer.pdf",
        ["visible_text", "invisible_text_layer", "possible_ocr_layer"],
        "Invisible text layer simulating searchable OCR.",
    )

    # 10. Image with a three-level alpha soft mask.
    doc = create_document()
    page = doc[0]

    rgba_pixels = bytes([
        255, 0, 0, 0,       # Fully transparent red.
        255, 0, 0, 128,     # Partially transparent red.
        255, 0, 0, 255,     # Fully opaque red.
    ])

    image = Image.frombytes("RGBA", (3, 1), rgba_pixels)
    image_stream = BytesIO()
    image.save(image_stream, format="PNG")

    page.insert_image(
        page.rect,
        stream=image_stream.getvalue(),
        overlay=True,
    )

    save_document(doc, "soft_mask_transparency.pdf")

    record(
        "soft_mask_transparency.pdf",
        ["image_with_soft_mask", "partial_transparency"],
        "Three-pixel RGBA image with transparent, partially transparent, "
        "and opaque regions.",
    )

    # 11. Explicit rectangular clipping path.
    generate_clipping_fixture(
        "rectangular_clipping.pdf",
        """
        q
        50 500 200 100 re
        W
        n
        0 1 0 rg
        0 450 300 200 re
        f
        Q
        """,
    )

    record(
        "rectangular_clipping.pdf",
        ["explicit_clipping_path", "rectangular_clipping"],
        "Green rectangle painted through an explicit rectangular clipping path.",
    )

    # 12. Explicit curved clipping path.
    generate_clipping_fixture(
        "curved_clipping.pdf",
        """
        q
        100 400 m
        100 550 400 550 400 400 c
        400 250 100 250 100 400 c
        h
        W
        n
        0 1 0 rg
        100 200 300 300 re
        f
        Q
        """,
    )

    record(
        "curved_clipping.pdf",
        ["explicit_clipping_path", "curved_clipping"],
        "Green rectangle painted through a closed curved clipping path.",
    )

    # 13. Form XObject BBox clipping.
    generate_form_bbox_clipping_fixture(
        "form_bbox_clipping.pdf",
    )

    record(
        "form_bbox_clipping.pdf",
        ["form_xobject", "form_bbox_clipping"],
        "Green rectangle extends beyond the Form XObject BBox "
        "and is clipped by its boundary.",
    )

    # Write the fixture manifest.
    manifest_path = OUTPUT_DIR / "manifest.json"

    manifest_path.write_text(
        json.dumps(manifest, indent=4),
        encoding="utf-8",
    )

    print()
    print(f"Generated {len(manifest['fixtures'])} PDF fixtures.")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    generate_fixtures()
