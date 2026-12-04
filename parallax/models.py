
"""Structured, serializable results produced by Parallax inspections."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

Box = tuple[float, float, float, float]
Point = tuple[float, float]


@dataclass(frozen=True)
class Character:
    """One extracted Unicode character and its location on a page."""

    text: str
    code_point: int
    bbox: Box
    origin: Point


@dataclass(frozen=True)
class TextSpan:
    """Extracted text and style information for a contiguous text span."""

    text: str
    bbox: Box
    font: str
    font_size: float
    color_rgb: tuple[int, int, int]
    alpha: int | None
    characters: tuple[Character, ...] = field(default_factory=tuple)
    rendering_types: tuple[int, ...] = field(default_factory=tuple)
    opacity_values: tuple[float, ...] = field(default_factory=tuple)
    paint_orders: tuple[int, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SpatialObject:
    """A drawing or image with its page location and available paint order."""

    kind: str
    bbox: Box
    paint_order: int | None
    source: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FormXObject:
    """A Form XObject and its reported bounding box."""

    xref: int
    name: str
    invoker_xref: int
    bbox: Box
    source: str = "Page.get_xobjects()"


@dataclass(frozen=True)
class PaintOperation:
    """One entry from PyMuPDF's page bounding-box log."""

    paint_order: int
    operation: str
    bbox: Box


@dataclass(frozen=True)
class ClippingPath:
    """An explicit clipping operation found in a PDF content stream."""

    operator: str
    path_operators: tuple[str, ...]
    has_curves: bool
    source: str
    form_name: str | None = None


@dataclass(frozen=True)
class Evidence:
    """Source evidence retained for a derived observation."""

    page_number: int
    bbox: Box | None
    text: str | None
    code_point: int | None
    property_name: str
    measured_value: Any
    source: str
    related_bbox: Box | None = None
    overlap_fraction: float | None = None


@dataclass(frozen=True)
class Observation:
    """A measured signal, its severity, and a cautious interpretation."""

    kind: str
    severity: str
    interpretation: str
    evidence: Evidence
    limitations: str = ""


@dataclass(frozen=True)
class PageInspection:
    """Extracted page content and geometry, with page numbers starting at one."""

    page_number: int
    width: float
    height: float
    rect: Box
    cropbox: Box
    mediabox: Box
    text_spans: tuple[TextSpan, ...]
    drawings: tuple[SpatialObject, ...]
    images: tuple[SpatialObject, ...]
    paint_log: tuple[PaintOperation, ...]
    form_xobjects: tuple[FormXObject, ...] = field(default_factory=tuple)
    clipping_paths: tuple[ClippingPath, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class InspectionResult:
    """Complete local inspection result, suitable for later CLI or UI use."""

    source: str
    pages: tuple[PageInspection, ...]
    observations: tuple[Observation, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly nested dictionary representation."""

        return asdict(self)
