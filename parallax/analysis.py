"""Evidence-backed, intentionally conservative PDF text observations."""

from __future__ import annotations

from collections.abc import Iterable

from .models import Box, Evidence, Observation, PageInspection, TextSpan
from .options import AnalysisOptions

ZERO_WIDTH_CODEPOINTS = frozenset(
    {
        0x034F,  # Combining grapheme joiner
        0x180E,  # Mongolian vowel separator (deprecated, but found in files)
        0x200B,  # Zero-width space
        0x200C,  # Zero-width non-joiner
        0x200D,  # Zero-width joiner
        0x2060,  # Word joiner
        0xFEFF,  # Zero-width no-break space / BOM
    }
)


def boxes_overlap(first: Box, second: Box) -> bool:
    """Return whether two non-empty axis-aligned boxes have positive overlap."""

    return (
        min(first[2], second[2]) > max(first[0], second[0])
        and min(first[3], second[3]) > max(first[1], second[1])
    )


def overlap_fraction(target: Box, covering: Box) -> float:
    """Return the fraction of ``target``'s area intersected by ``covering``."""

    target_area = max(0.0, target[2] - target[0]) * max(0.0, target[3] - target[1])
    if target_area == 0:
        return 0.0
    width = max(0.0, min(target[2], covering[2]) - max(target[0], covering[0]))
    height = max(0.0, min(target[3], covering[3]) - max(target[1], covering[1]))
    return min(1.0, width * height / target_area)


def contains_zero_width(text: str) -> bool:
    """Return whether text contains a code point in the explicit zero-width set."""

    return any(ord(character) in ZERO_WIDTH_CODEPOINTS for character in text)


def build_observations(
    page: PageInspection,
    *,
    options: AnalysisOptions,
) -> list[Observation]:
    """Build findings while retaining the measurements and APIs that support them."""

    observations: list[Observation] = []
    page_box = page.rect

    def add_span_observation(
        kind: str,
        span: TextSpan,
        property_name: str,
        measured_value: object,
        source: str,
        interpretation: str,
        *,
        severity: str = "low",
        code_point: int | None = None,
        limitations: str = "",
        bbox: Box | None = None,
    ) -> None:
        observations.append(
            Observation(
                kind=kind,
                severity=severity,
                interpretation=interpretation,
                evidence=Evidence(
                    page_number=page.page_number,
                    bbox=bbox if bbox is not None else span.bbox,
                    text=span.text,
                    code_point=code_point,
                    property_name=property_name,
                    measured_value=measured_value,
                    source=source,
                ),
                limitations=limitations,
            )
        )

    for graphic in page.images:
        if graphic.details.get("has_soft_mask") is not True:
            continue

        observations.append(
            Observation(
                kind="image_with_soft_mask",
                severity="info",
                interpretation=(
                    "This image has an associated soft mask, which can represent "
                    "pixel-level transparency. Transparency is a normal PDF feature "
                    "and does not establish concealment or malicious intent."
                ),
                evidence=Evidence(
                    page_number=page.page_number,
                    bbox=graphic.bbox,
                    text=None,
                    code_point=None,
                    property_name="image_soft_mask_metadata",
                    measured_value={
                        "image_xref": graphic.details.get("xref"),
                        "image_width": graphic.details.get("width"),
                        "image_height": graphic.details.get("height"),
                        "soft_mask_xref": graphic.details.get("soft_mask_xref"),
                        "soft_mask_width": graphic.details.get("soft_mask_width"),
                        "soft_mask_height": graphic.details.get("soft_mask_height"),
                        "soft_mask_colorspace": graphic.details.get("soft_mask_colorspace"),
                        "soft_mask_bpc": graphic.details.get("soft_mask_bpc"),
                        "metadata_available": graphic.details.get(
                            "soft_mask_metadata_available"
                        ),
                    },
                    source=graphic.source,
                ),
                limitations=(
                    "The presence of a soft mask establishes transparency metadata, "
                    "not the rendered opacity of individual pixels or the purpose "
                    "of the image."
                ),
            )
        )
    for span in page.text_spans:
        invisible_trace = 3 in span.rendering_types
        zero_opacity = (
            span.alpha == 0
            or any(opacity <= 0 for opacity in span.opacity_values)
        )
        if invisible_trace or zero_opacity:
            trace_type = 3 if invisible_trace else None
            add_span_observation(
                "invisible_text_rendering",
                span,
                "rendering_type_or_opacity",
                3 if invisible_trace else {
                    "rendering_types": span.rendering_types,
                    "trace_opacity": span.opacity_values,
                    "span_alpha": span.alpha,
                    "invisible_render_type": trace_type,
                },
                "Page.get_texttrace() and Page.get_text('rawdict').span.alpha",
                "Text was extracted with an invisible rendering trace. This can be a legitimate OCR or accessibility layer; intent is undetermined.",
                severity="info",
                limitations="Text trace identifies paint behavior, not why the text was included or whether it aligns with a scan.",
            )
        if span.font_size < options.small_text_threshold:
            add_span_observation(
                "very_small_text",
                span,
                "font_size_points",
                span.font_size,
                "Page.get_text('rawdict').span.size",
                f"Font size is below the configurable {options.small_text_threshold:g} point threshold; small type can be legitimate.",
                limitations="Font size alone does not establish concealment or intent.",
            )
        if span.color_rgb == (255, 255, 255):
            add_span_observation(
                "white_text_color",
                span,
                "text_color_rgb",
                span.color_rgb,
                "Page.get_text('rawdict').span.color",
                "Text uses white as its extracted color. Background contrast was not established, so visibility is undetermined.",
                severity="info",
                limitations="This color observation is not a visibility verdict; consult rendered contrast evidence when available.",
            )

        px0, py0, px1, py1 = page_box
        outside_chars: list[dict[str, object]] = []
        for character in span.characters:
            x0, y0, x1, y1 = character.bbox
            outside = {
                "left": max(0.0, px0 - x0),
                "top": max(0.0, py0 - y0),
                "right": max(0.0, x1 - px1),
                "bottom": max(0.0, y1 - py1),
            }
            outside = {side: distance for side, distance in outside.items() if distance > options.off_page_tolerance}
            if outside:
                outside_chars.append(
                    {
                        "character": character.text,
                        "code_point": character.code_point,
                        "bbox": character.bbox,
                        "outside_by_points": outside,
                    }
                )
        if not span.characters:
            x0, y0, x1, y1 = span.bbox
            outside = {
                "left": max(0.0, px0 - x0),
                "top": max(0.0, py0 - y0),
                "right": max(0.0, x1 - px1),
                "bottom": max(0.0, y1 - py1),
            }
            outside = {side: distance for side, distance in outside.items() if distance > options.off_page_tolerance}
            if outside:
                outside_chars.append({"bbox": span.bbox, "outside_by_points": outside})
        if outside_chars:
            first_char = outside_chars[0].get("code_point")
            add_span_observation(
                "text_outside_page",
                span,
                "character_bboxes_vs_page_rect",
                {
                    "page_rect": page_box,
                    "tolerance_points": options.off_page_tolerance,
                    "partially_or_fully_outside_characters": outside_chars,
                },
                "Page.get_text('rawdict').char.bbox and Page.rect",
                "One or more character boxes extend beyond the visible page rectangle.",
                code_point=int(first_char) if first_char is not None else None,
                limitations="Character bounds are geometric estimates; a configurable tolerance avoids flags caused by sub-point rounding differences.",
            )

        for character in span.characters:
            if character.code_point not in ZERO_WIDTH_CODEPOINTS:
                if character.code_point != 0xFFFD:
                    continue
                add_span_observation(
                    "unicode_replacement_character",
                    span,
                    "unicode_code_point",
                    "U+FFFD",
                    "Page.get_text('rawdict').char.c",
                    "Text extraction returned the replacement character; the original source character cannot be established from this signal alone.",
                    severity="info",
                    code_point=character.code_point,
                    limitations="Unicode characters can be legitimate in shaping, accessibility, or language-specific text.",
                    bbox=character.bbox,
                )
            else:
                add_span_observation(
                    "zero_width_unicode",
                    span,
                    "unicode_code_point",
                    f"U+{character.code_point:04X}",
                    "Page.get_text('rawdict').char.c",
                    "A zero-width Unicode code point was extracted. It can be used legitimately; review its context.",
                    code_point=character.code_point,
                    limitations="Unicode characters can be legitimate in shaping, accessibility, or language-specific text.",
                    bbox=character.bbox,
                )

        for graphic in (*page.drawings, *page.images):
            if graphic.paint_order is None:
                continue
            text_orders = [order for order in span.paint_orders if order >= 0]
            if not text_orders or graphic.paint_order <= max(text_orders):
                continue
            fraction = overlap_fraction(span.bbox, graphic.bbox)
            if fraction <= 0:
                continue
            fill_opacity = graphic.details.get("fill_opacity")
            stroke_opacity = graphic.details.get("stroke_opacity")
            if graphic.kind == "drawing" and graphic.details.get("fill") is not None and fill_opacity is not None:
                object_opacity: float | None = float(fill_opacity)
            elif graphic.kind == "drawing" and graphic.details.get("color") is not None and stroke_opacity is not None:
                object_opacity = float(stroke_opacity)
            else:
                object_opacity = None
            if object_opacity is not None and object_opacity <= 0:
                continue
            strength = "stronger" if fraction >= 0.6 and object_opacity is not None and object_opacity >= 0.95 else "weaker"
            observations.append(
                Observation(
                    kind="possible_later_object_overlap",
                    severity="low" if strength == "stronger" else "info",
                    interpretation=(
                        "A later drawing or image overlaps this text geometry. This is only a potential occlusion signal; transparency, clipping, glyph shape, and complete coverage were not established. Text and object boxes do not establish glyph coverage or concealment."
                    ),
                    evidence=Evidence(
                        page_number=page.page_number,
                        bbox=span.bbox,
                        text=span.text,
                        code_point=None,
                        property_name="later_object_bbox_overlap_fraction",
                        measured_value={
                            "bbox_overlap_fraction": fraction,
                            "object_kind": graphic.kind,
                            "object_opacity": object_opacity,
                            "object_has_soft_mask": graphic.details.get("has_soft_mask"),
                            "text_paint_order": max(text_orders),
                            "object_paint_order": graphic.paint_order,
                            "overlap_signal_strength": strength,
                        },
                        source=f"{graphic.source} and page paint order",
                        related_bbox=graphic.bbox,
                        overlap_fraction=fraction,
                    ),
                    limitations=(
                        "The overlap is between bounding boxes. Image transparency may be unknown, and vector fill/stroke details do not prove pixel-level coverage."
                    ),
                )
            )
    return observations


def flatten_characters(spans: Iterable[TextSpan]) -> tuple[str, ...]:
    """Return characters as text values for small analysis clients."""

    return tuple(character.text for span in spans for character in span.characters)
