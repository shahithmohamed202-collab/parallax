"""Experimental PDFium extraction adapter for Parallax."""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from pypdfium2 import raw

from parallax.models import Character, TextSpan


def _normalise_box(
    bounds: tuple[float, float, float, float],
    crop_box: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Convert PDFium bounds to crop-relative, top-left coordinates."""

    left, bottom, right, top = bounds
    crop_left, _, _, crop_top = crop_box

    return (
        float(left - crop_left),
        float(crop_top - top),
        float(right - crop_left),
        float(crop_top - bottom),
    )


def _fill_colour(obj: Any) -> tuple[int, int, int, int] | None:
    """Read an object's fill colour as RGBA."""

    channels = [ctypes.c_uint() for _ in range(4)]

    success = raw.FPDFPageObj_GetFillColor(
        obj.raw,
        *(ctypes.byref(channel) for channel in channels),
    )

    if not success:
        return None

    return tuple(channel.value for channel in channels)


def _native_pointer(obj: Any) -> int:
    """Return the native PDFium page-object pointer."""

    return ctypes.cast(obj.raw, ctypes.c_void_p).value


def _character_groups(
    textpage: Any,
    crop_box: tuple[float, float, float, float],
) -> dict[int, list[Character]]:
    """Group genuine character geometry by originating PDFium object."""

    groups: dict[int, list[Character]] = {}

    for index in range(textpage.count_chars()):
        character_text = textpage.get_text_range(index, 1)

        if not character_text or character_text in ("\\r", "\\n"):
            continue

        if len(character_text) != 1:
            continue

        obj = textpage.get_textobj(index)

        if obj is None:
            continue

        pointer = _native_pointer(obj)
        bounds = textpage.get_charbox(index)

        if bounds is None:
            continue

        bbox = _normalise_box(bounds, crop_box)

        origin_x = ctypes.c_double()
        origin_y = ctypes.c_double()

        success = raw.FPDFText_GetCharOrigin(
            textpage.raw,
            index,
            ctypes.byref(origin_x),
            ctypes.byref(origin_y),
        )

        if not success:
            continue

        crop_left, _, _, crop_top = crop_box

        character = Character(
            text=character_text,
            code_point=ord(character_text),
            bbox=bbox,
            origin=(
                float(origin_x.value - crop_left),
                float(crop_top - origin_y.value),
            ),
        )

        groups.setdefault(pointer, []).append(character)

    return groups


def _extract_text_objects(
    page: Any,
    textpage: Any,
) -> tuple[TextSpan, ...]:
    """Extract PDFium text objects as Parallax-compatible spans."""

    crop_box = tuple(float(value) for value in page.get_cropbox())

    character_groups = _character_groups(
        textpage,
        crop_box,
    )

    spans: list[TextSpan] = []

    for obj in page.get_objects(textpage=textpage):
        if not isinstance(obj, pdfium.PdfTextObj):
            continue

        text = obj.extract()

        if not text:
            continue

        bounds = obj.get_bounds()

        if bounds is None:
            continue

        bbox = _normalise_box(bounds, crop_box)
        colour = _fill_colour(obj)
        pointer = _native_pointer(obj)

        candidates = character_groups.get(pointer, [])
        reconstructed_text = "".join(item.text for item in candidates)

        # Never attach partial or mismatched character geometry.
        characters = (
            tuple(candidates)
            if reconstructed_text == text
            else ()
        )

        font = obj.get_font()

        try:
            font_name = font.get_base_name() if font else "unknown"
        except (AttributeError, RuntimeError):
            font_name = "unknown"

        spans.append(
            TextSpan(
                text=text,
                bbox=bbox,
                font=font_name or "unknown",
                font_size=float(obj.get_font_size()),
                color_rgb=colour[:3] if colour else (0, 0, 0),
                alpha=colour[3] if colour else None,
                characters=characters,
                rendering_types=(
                    int(raw.FPDFTextObj_GetTextRenderMode(obj.raw)),
                ),
                opacity_values=(
                    colour[3] / 255.0 if colour else 1.0,
                ),
                paint_orders=(),
            )
        )

    return tuple(spans)


def inspect_pdfium(path: str | Path) -> tuple[dict[str, Any], ...]:
    """Extract experimental page data using PDFium."""

    source = Path(path)

    if not source.is_file():
        raise FileNotFoundError(f"PDF file not found: {source}")

    document = pdfium.PdfDocument(str(source))
    results: list[dict[str, Any]] = []

    try:
        for page_index in range(len(document)):
            page = document[page_index]
            textpage = page.get_textpage()

            try:
                width, height = page.get_size()
                spans = _extract_text_objects(page, textpage)

                results.append(
                    {
                        "page_number": page_index + 1,
                        "width": float(width),
                        "height": float(height),
                        "rect": (0.0, 0.0, float(width), float(height)),
                        "rotation": page.get_rotation(),
                        "text_spans": spans,
                    }
                )
            finally:
                textpage.close()
                page.close()
    finally:
        document.close()

    return tuple(results)


