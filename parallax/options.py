"""Configurable thresholds and resource limits for PDF analysis."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AnalysisOptions:
    """Options for conservative visibility analysis.

    ``small_text_threshold`` and ``contrast_threshold`` are measured in PDF
    points and WCAG-style contrast ratio respectively. Background variation is
    measured as a normalized luminance spread (0 to 1). Rendering is capped by
    ``max_render_pixels`` to bound memory use on unusually large pages.
    """

    small_text_threshold: float = 3.0
    contrast_threshold: float = 3.0
    render_scale: float = 2.0
    off_page_tolerance: float = 0.5
    background_variation_tolerance: float = 0.08
    max_render_pixels: int = 16_000_000

    def __post_init__(self) -> None:
        if self.small_text_threshold < 0:
            raise ValueError("small_text_threshold must be zero or greater")
        if self.contrast_threshold < 1:
            raise ValueError("contrast_threshold must be at least 1")
        if self.render_scale <= 0:
            raise ValueError("render_scale must be greater than zero")
        if self.off_page_tolerance < 0:
            raise ValueError("off_page_tolerance must be zero or greater")
        if self.background_variation_tolerance < 0:
            raise ValueError("background_variation_tolerance must be zero or greater")
        if self.max_render_pixels < 1:
            raise ValueError("max_render_pixels must be at least 1")
