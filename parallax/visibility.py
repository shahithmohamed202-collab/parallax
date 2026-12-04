"""Rendered-pixel contrast estimates for extracted text spans."""

from __future__ import annotations

import numpy as np
import pymupdf

from .analysis import ZERO_WIDTH_CODEPOINTS
from .models import Evidence, Observation, PageInspection, TextSpan
from .options import AnalysisOptions

_MAX_CHARACTER_SAMPLES_PER_SPAN = 64


def _linear_luminance(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB triples to relative luminance using the WCAG transfer curve."""

    channels = rgb.astype(np.float64) / 255.0
    linear = np.where(channels <= 0.04045, channels / 12.92, ((channels + 0.055) / 1.055) ** 2.4)
    return linear @ np.array([0.2126, 0.7152, 0.0722])


def _contrast_ratio(first: np.ndarray, second: np.ndarray) -> float:
    first_luminance = float(_linear_luminance(first.reshape(1, 3))[0])
    second_luminance = float(_linear_luminance(second.reshape(1, 3))[0])
    lighter, darker = max(first_luminance, second_luminance), min(first_luminance, second_luminance)
    return (lighter + 0.05) / (darker + 0.05)


def _pixel_rect(
    bbox: tuple[float, float, float, float],
    page: pymupdf.Page,
    pixmap: pymupdf.Pixmap,
    scale: float,
) -> tuple[int, int, int, int]:
    rect = pymupdf.Rect(bbox)
    if page.rotation:
        rect *= page.rotation_matrix
    rect *= pymupdf.Matrix(scale, scale)
    return (
        max(0, int(np.floor(rect.x0 - pixmap.x))),
        max(0, int(np.floor(rect.y0 - pixmap.y))),
        min(pixmap.width, int(np.ceil(rect.x1 - pixmap.x))),
        min(pixmap.height, int(np.ceil(rect.y1 - pixmap.y))),
    )


def _estimate_background(
    image: np.ndarray,
    rect: tuple[int, int, int, int],
    foreground: np.ndarray,
) -> np.ndarray | None:
    x0, y0, x1, y1 = rect
    if x1 <= x0 or y1 <= y0:
        return None
    pixels = image[y0:y1, x0:x1, :3].reshape(-1, 3)
    if pixels.size == 0:
        return None

    # Exclude pixels close to the declared foreground color to reduce glyph
    # ink and anti-aliased edges in the background estimate. If that removes
    # everything (for example white text on a white page), use all pixels.
    distance = np.max(np.abs(pixels.astype(np.int16) - foreground.astype(np.int16)), axis=1)
    background_pixels = pixels[distance > 8]
    if len(background_pixels) < max(8, len(pixels) // 20):
        background_pixels = pixels
    return np.median(background_pixels, axis=0).astype(np.float64)


def _effective_opacity(span: TextSpan) -> float:
    opacity = span.alpha / 255.0 if span.alpha is not None else 1.0
    if span.opacity_values:
        opacity *= max(0.0, min(1.0, float(np.mean(span.opacity_values))))
    return max(0.0, min(1.0, opacity))


def render_page(page: pymupdf.Page, options: AnalysisOptions) -> tuple[pymupdf.Pixmap, float]:
    """Render a page locally, reducing scale if needed to cap pixel memory."""

    bounds = page.rect
    scale = options.render_scale
    estimated_pixels = max(1.0, bounds.width * bounds.height * scale * scale)
    if estimated_pixels > options.max_render_pixels:
        scale *= (options.max_render_pixels / estimated_pixels) ** 0.5
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False, annots=False
    )
    while pixmap.width * pixmap.height > options.max_render_pixels:
        actual_pixels = pixmap.width * pixmap.height
        scale *= (options.max_render_pixels / actual_pixels) ** 0.5 * 0.98
        del pixmap
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            colorspace=pymupdf.csRGB,
            alpha=False,
            annots=False,
        )
    return pixmap, scale


def analyze_rendered_visibility(
    page: pymupdf.Page,
    inspection: PageInspection,
    pixmap: pymupdf.Pixmap,
    scale: float,
    options: AnalysisOptions,
) -> list[Observation]:
    """Estimate style-to-background contrast for text using local rendered pixels."""

    image = np.frombuffer(pixmap.samples_mv, dtype=np.uint8).reshape(
        pixmap.height, pixmap.width, pixmap.n
    )
    findings: list[Observation] = []
    for span in inspection.text_spans:
        if 3 in span.rendering_types or _effective_opacity(span) == 0:
            continue
        foreground = np.asarray(span.color_rgb, dtype=np.float64)
        opacity = _effective_opacity(span)
        characters = [
            character
            for character in span.characters
            if character.text
            and not character.text.isspace()
            and character.code_point not in ZERO_WIDTH_CODEPOINTS
        ]
        if len(characters) > _MAX_CHARACTER_SAMPLES_PER_SPAN:
            sample_indexes = np.linspace(
                0,
                len(characters) - 1,
                _MAX_CHARACTER_SAMPLES_PER_SPAN,
                dtype=int,
            )
            characters = [characters[index] for index in sample_indexes]
        boxes = [character.bbox for character in characters] or [span.bbox]

        samples: list[tuple[float, np.ndarray]] = []
        for bbox in boxes:
            rect = _pixel_rect(bbox, page, pixmap, scale)
            estimate = _estimate_background(image, rect, foreground)
            if estimate is None:
                continue
            background = estimate
            displayed_foreground = opacity * foreground + (1 - opacity) * background
            samples.append((_contrast_ratio(displayed_foreground, background), background))
        if not samples:
            continue

        ratios = np.asarray([sample[0] for sample in samples], dtype=np.float64)
        backgrounds = np.asarray([sample[1] for sample in samples], dtype=np.float64)
        background_luminances = _linear_luminance(backgrounds)
        variation = float(
            np.percentile(background_luminances, 90)
            - np.percentile(background_luminances, 10)
        )
        low_contrast_count = int(np.count_nonzero(ratios < options.contrast_threshold))
        if low_contrast_count == 0:
            continue

        uncertain = variation > options.background_variation_tolerance
        worst_ratio = float(np.min(ratios))
        estimated_background = np.median(backgrounds, axis=0)
        findings.append(
            Observation(
                kind="low_contrast_text",
                severity="info" if uncertain else "low",
                interpretation=(
                    "Estimated text-to-background contrast is below the configured threshold. "
                    "This is a visibility signal and does not establish intent."
                ),
                evidence=Evidence(
                    page_number=inspection.page_number,
                    bbox=span.bbox,
                    text=span.text,
                    code_point=None,
                    property_name="rendered_background_contrast_ratio",
                    measured_value={
                        "contrast_ratio": round(worst_ratio, 4),
                        "median_character_contrast_ratio": round(float(np.median(ratios)), 4),
                        "low_contrast_character_count": low_contrast_count,
                        "sampled_character_count": len(samples),
                        "threshold": options.contrast_threshold,
                        "text_color_rgb": span.color_rgb,
                        "estimated_background_rgb": tuple(
                            round(value) for value in estimated_background
                        ),
                        "background_luminance_spread": round(variation, 5),
                        "estimated_opacity": round(opacity, 4),
                    },
                    source=(
                        "Page.get_pixmap() local span pixels and "
                        "Page.get_text('rawdict').span.color"
                    ),
                ),
                limitations=(
                    "Character-local samples vary across the span; image texture, gradients, "
                    "overlapping graphics, and text overprint make a single contrast ratio uncertain."
                    if uncertain
                    else "Contrast uses up to 64 non-space character boxes; touching or overlapping glyph boxes can mix foreground and background pixels."
                ),
            )
        )
    return findings


