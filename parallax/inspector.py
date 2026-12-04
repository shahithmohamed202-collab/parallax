
"""Local PDF extraction using the installed PyMuPDF interfaces."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pymupdf
from pypdf import PdfReader

from .analysis import build_observations
from .clipping import inspect_clipping_paths_from_reader
from .models import (
    Box,
    Character,
    FormXObject,
    InspectionResult,
    PageInspection,
    PaintOperation,
    SpatialObject,
    TextSpan,
)
from .options import AnalysisOptions
from .visibility import analyze_rendered_visibility, render_page


class PdfInspectionError(ValueError):
    """Raised when a file cannot be opened or inspected as a PDF."""


def _box(rect: Any) -> Box:
    return (float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]))


def _overlap_ratio(first: Box, second: Box) -> float:
    width = max(0.0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    return width * height / area if area else 0.0


def _trace_text(trace: dict[str, Any]) -> str:
    return "".join(
        chr(int(char[0]))
        for char in trace.get("chars", ())
        if char[0] >= 0
    )


def _trace_matches_span(
    trace: dict[str, Any],
    text: str,
    bbox: Box,
    font_size: float,
    color_rgb: tuple[int, int, int],
) -> tuple[bool, float, float]:
    trace_text = _trace_text(trace)
    overlap = _overlap_ratio(bbox, _box(trace["bbox"]))
    text_match = bool(trace_text and trace_text == text)

    if overlap < 0.5:
        return False, overlap, float("inf")

    trace_size = float(trace.get("size", font_size))
    trace_color = tuple(
        float(channel) * 255
        for channel in trace.get("color", (0, 0, 0))[:3]
    )
    color_distance = sum(
        abs(trace_color[i] - color_rgb[i]) for i in range(3)
    )

    # Exact text and high geometric overlap are both required. Size and color
    # disambiguate overprinted spans; stable trace order breaks exact ties.
    score = (
        (1_000_000 if text_match else 0)
        + overlap * 1_000
        - abs(trace_size - font_size) * 10
        - color_distance
    )

    return True, overlap, score


def _paint_log(page: pymupdf.Page) -> tuple[PaintOperation, ...]:
    operations: list[PaintOperation] = []

    for index, item in enumerate(page.get_bboxlog()):
        operation, bbox = item[:2]
        operations.append(
            PaintOperation(index, str(operation), _box(bbox))
        )

    return tuple(operations)


def _trace_for_span(
    span_text: str,
    span_box: Box,
    font_size: float,
    color_rgb: tuple[int, int, int],
    traces: list[dict[str, Any]],
    unmatched_trace_indexes: set[int],
) -> list[dict[str, Any]]:
    candidates: list[tuple[float, int]] = []

    for index in unmatched_trace_indexes:
        matched, _overlap, score = _trace_matches_span(
            traces[index], span_text, span_box, font_size, color_rgb
        )

        if matched:
            candidates.append((score, index))

    if not candidates:
        return []

    _score, best_index = max(
        candidates,
        key=lambda item: (item[0], -item[1]),
    )
    unmatched_trace_indexes.remove(best_index)

    return [traces[best_index]]


def _text_spans(page: pymupdf.Page) -> tuple[TextSpan, ...]:
    raw = page.get_text("rawdict")
    traces = page.get_texttrace()
    result: list[TextSpan] = []
    unmatched_trace_indexes = set(range(len(traces)))

    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                chars = tuple(
                    Character(
                        text=str(char.get("c", "")),
                        code_point=ord(str(char.get("c", "\0"))[0]),
                        bbox=_box(char["bbox"]),
                        origin=(
                            float(char["origin"][0]),
                            float(char["origin"][1]),
                        ),
                    )
                    for char in span.get("chars", [])
                    if char.get("c")
                )

                text = "".join(character.text for character in chars)
                bbox = _box(span["bbox"])
                packed_color = int(span.get("color", 0))
                color = (
                    (packed_color >> 16) & 0xFF,
                    (packed_color >> 8) & 0xFF,
                    packed_color & 0xFF,
                )
                font_size = float(span.get("size", 0.0))

                matches = _trace_for_span(
                    text,
                    bbox,
                    font_size,
                    color,
                    traces,
                    unmatched_trace_indexes,
                )

                result.append(
                    TextSpan(
                        text=text,
                        bbox=bbox,
                        font=str(span.get("font", "")),
                        font_size=font_size,
                        color_rgb=color,
                        alpha=int(span["alpha"]) if "alpha" in span else None,
                        characters=chars,
                        rendering_types=tuple(
                            int(trace.get("type", -1))
                            for trace in matches
                        ),
                        opacity_values=tuple(
                            float(trace["opacity"])
                            for trace in matches
                            if "opacity" in trace
                        ),
                        paint_orders=tuple(
                            int(trace["seqno"])
                            for trace in matches
                            if "seqno" in trace
                        ),
                    )
                )

    # TextPage extraction clips to the page rectangle. Trace data still includes
    # positioned text outside that rectangle, which is important evidence here.
    for trace_index in sorted(unmatched_trace_indexes):
        trace = traces[trace_index]

        trace_chars = tuple(
            Character(
                text=chr(int(char[0])) if int(char[0]) >= 0 else "",
                code_point=int(char[0]),
                origin=(float(char[2][0]), float(char[2][1])),
                bbox=_box(char[3]),
            )
            for char in trace.get("chars", ())
            if int(char[0]) >= 0
        )

        rgb = tuple(
            max(0, min(255, round(float(channel) * 255)))
            for channel in trace.get("color", (0.0, 0.0, 0.0))[:3]
        )

        result.append(
            TextSpan(
                text="".join(character.text for character in trace_chars),
                bbox=_box(trace["bbox"]),
                font=str(trace.get("font", "")),
                font_size=float(trace.get("size", 0.0)),
                color_rgb=(rgb[0], rgb[1], rgb[2]),
                alpha=None,
                characters=trace_chars,
                rendering_types=(int(trace.get("type", -1)),),
                opacity_values=(
                    (float(trace["opacity"]),)
                    if "opacity" in trace
                    else ()
                ),
                paint_orders=(
                    (int(trace["seqno"]),)
                    if "seqno" in trace
                    else ()
                ),
            )
        )

    return tuple(result)


def _form_xobjects(page: pymupdf.Page) -> tuple[FormXObject, ...]:
    """Extract Form XObject references and their reported bounding boxes."""

    result: list[FormXObject] = []

    for item in page.get_xobjects():
        if len(item) < 4:
            continue

        xref, name, invoker_xref, bbox = item[:4]

        result.append(
            FormXObject(
                xref=int(xref),
                name=str(name),
                invoker_xref=int(invoker_xref),
                bbox=_box(bbox),
            )
        )

    return tuple(result)


def _soft_mask_details(
    page: pymupdf.Page,
    image_xref: int,
) -> dict[str, Any]:
    """Return basic soft-mask metadata when PyMuPDF can extract it."""

    unavailable = {
        "soft_mask_xref": None,
        "soft_mask_width": None,
        "soft_mask_height": None,
        "soft_mask_colorspace": None,
        "soft_mask_bpc": None,
        "soft_mask_metadata_available": False,
    }

    if image_xref <= 0:
        return unavailable

    try:
        image_data = page.parent.extract_image(image_xref)
        soft_mask_xref = int(image_data.get("smask", 0) or 0)

        if soft_mask_xref <= 0:
            return unavailable

        mask_data = page.parent.extract_image(soft_mask_xref)

        return {
            "soft_mask_xref": soft_mask_xref,
            "soft_mask_width": int(mask_data.get("width", 0)),
            "soft_mask_height": int(mask_data.get("height", 0)),
            "soft_mask_colorspace": mask_data.get("cs-name"),
            "soft_mask_bpc": int(mask_data.get("bpc", 0)),
            "soft_mask_metadata_available": True,
        }

    except (KeyError, TypeError, ValueError, RuntimeError):
        return unavailable


def _page_inspection(
    page: pymupdf.Page,
    number: int,
    clipping_reader: PdfReader,
) -> PageInspection:
    """Collect structured inspection data for one page."""

    paint_log = _paint_log(page)
    drawings: list[SpatialObject] = []

    for drawing in page.get_drawings():
        rect = drawing.get("rect")

        if rect is None:
            continue

        seqno = drawing.get("seqno")

        drawings.append(
            SpatialObject(
                kind="drawing",
                bbox=_box(rect),
                paint_order=int(seqno) if seqno is not None else None,
                source="Page.get_drawings()",
                details={
                    "type": drawing.get("type"),
                    "fill": drawing.get("fill"),
                    "color": drawing.get("color"),
                    "fill_opacity": drawing.get("fill_opacity"),
                    "stroke_opacity": drawing.get("stroke_opacity"),
                },
            )
        )

    images: list[SpatialObject] = []

    image_operations = [
        operation
        for operation in paint_log
        if operation.operation == "fill-image"
    ]
    used_image_orders: set[int] = set()

    for image in page.get_image_info(xrefs=True):
        image_box = _box(image["bbox"])

        matching_operation = next(
            (
                operation
                for operation in image_operations
                if operation.paint_order not in used_image_orders
                and _overlap_ratio(image_box, operation.bbox) > 0.95
            ),
            None,
        )

        if matching_operation is not None:
            used_image_orders.add(matching_operation.paint_order)

        image_xref = int(image.get("xref", 0))

        images.append(
            SpatialObject(
                kind="image",
                bbox=image_box,
                paint_order=(
                    matching_operation.paint_order
                    if matching_operation is not None
                    else None
                ),
                source=(
                    "Page.get_image_info(xrefs=True) "
                    "and ordered fill-image paint log"
                ),
                details={
                    "xref": image_xref,
                    "width": int(image.get("width", 0)),
                    "height": int(image.get("height", 0)),
                    "has_soft_mask": bool(image.get("has-mask", False)),
                    **_soft_mask_details(page, image_xref),
                },
            )
        )

    rect = page.rect

    return PageInspection(
        page_number=number,
        width=float(rect.width),
        height=float(rect.height),
        rect=_box(rect),
        cropbox=_box(page.cropbox),
        mediabox=_box(page.mediabox),
        text_spans=_text_spans(page),
        drawings=tuple(drawings),
        images=tuple(images),
        paint_log=paint_log,
        form_xobjects=_form_xobjects(page),
        clipping_paths=inspect_clipping_paths_from_reader(
            clipping_reader,
            number,
        ),
    )


def inspect_pdf(
    path: str | Path,
    *,
    small_text_threshold: float = 3.0,
    options: AnalysisOptions | None = None,
) -> InspectionResult:
    """Inspect a local PDF and return structured content plus measured observations.

    No document content is transmitted. ``small_text_threshold`` is measured in
    PDF points and controls only the informational small-text observation.
    """

    if options is None:
        options = AnalysisOptions(small_text_threshold=small_text_threshold)
    elif small_text_threshold != 3.0:
        options = replace(options, small_text_threshold=small_text_threshold)

    source = Path(path).expanduser()

    if not source.is_file():
        raise FileNotFoundError(f"PDF file does not exist: {source}")

    try:
        document = pymupdf.open(source)
    except Exception as exc:
        raise PdfInspectionError(
            f"Could not open PDF '{source}': {exc}"
        ) from exc

    clipping_reader: PdfReader | None = None

    try:
        if document.needs_pass:
            raise PdfInspectionError(
                f"PDF is password-protected: {source}"
            )

        clipping_reader = PdfReader(str(source))

        pages_list: list[PageInspection] = []
        observations_list = []

        for index, page in enumerate(document):
            page_number = index + 1

            try:
                inspection = _page_inspection(
                    page,
                    page_number,
                    clipping_reader,
                )

                pages_list.append(inspection)

                observations_list.extend(
                    build_observations(inspection, options=options)
                )

                pixmap, scale = render_page(page, options)

                observations_list.extend(
                    analyze_rendered_visibility(
                        page,
                        inspection,
                        pixmap,
                        scale,
                        options,
                    )
                )

                del pixmap

            except Exception as exc:
                raise PdfInspectionError(
                    f"Could not inspect page {page_number} "
                    f"in PDF '{source}': {exc}"
                ) from exc

        pages = tuple(pages_list)
        observations = tuple(observations_list)

    except PdfInspectionError:
        raise

    except Exception as exc:
        raise PdfInspectionError(
            f"Could not inspect PDF '{source}': {exc}"
        ) from exc

    finally:
        try:
            if clipping_reader is not None:
                clipping_reader.close()
        finally:
            document.close()

    return InspectionResult(
        str(source.resolve()),
        pages,
        observations,
    )
