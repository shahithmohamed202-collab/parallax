"""Local-first PDF inspection with evidence-backed observations."""

from .analysis import ZERO_WIDTH_CODEPOINTS, boxes_overlap, contains_zero_width, overlap_fraction
from .inspector import PdfInspectionError, inspect_pdf
from .models import (
    Character,
    Evidence,
    InspectionResult,
    Observation,
    PageInspection,
    PaintOperation,
    SpatialObject,
    TextSpan,
)
from .options import AnalysisOptions

__all__ = [
    "ZERO_WIDTH_CODEPOINTS",
    "AnalysisOptions",
    "Character",
    "Evidence",
    "InspectionResult",
    "Observation",
    "PageInspection",
    "PaintOperation",
    "PdfInspectionError",
    "SpatialObject",
    "TextSpan",
    "boxes_overlap",
    "contains_zero_width",
    "inspect_pdf",
    "overlap_fraction",
]
