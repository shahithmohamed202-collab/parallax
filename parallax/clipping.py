
"""Extract explicit PDF clipping paths and invoked Form XObject boundaries."""

from __future__ import annotations

from typing import Any

from pypdf import PdfReader
from pypdf.generic import ContentStream

from parallax.models import ClippingPath

PATH_OPERATORS = frozenset(
    {
        b"m",
        b"l",
        b"c",
        b"v",
        b"y",
        b"h",
        b"re",
    }
)

CURVE_OPERATORS = frozenset({b"c", b"v", b"y"})
CLIPPING_OPERATORS = frozenset({b"W", b"W*"})

PATH_END_OPERATORS = frozenset(
    {
        b"n",
        b"S",
        b"s",
        b"f",
        b"F",
        b"f*",
        b"B",
        b"B*",
        b"b",
        b"b*",
    }
)

MAX_FORM_DEPTH = 20


def _resolve(value: Any) -> Any:
    """Resolve an indirect PDF object when possible."""

    getter = getattr(value, "get_object", None)
    return getter() if callable(getter) else value


def _parse_stream(stream: Any, reader: PdfReader) -> list[tuple[Any, bytes]]:
    """Return parsed content-stream operations."""

    if stream is None:
        return []

    parsed = ContentStream(stream, reader)
    return list(parsed.operations)


def _form_resources(form: Any, inherited: Any) -> Any:
    """Return Form resources, falling back to the invoking resources."""

    resources = _resolve(form.get("/Resources"))

    if resources is None:
        return _resolve(inherited)

    return resources


def _collect_operations(
    stream: Any,
    reader: PdfReader,
    resources: Any,
    *,
    source: str,
    form_name: str | None,
    depth: int,
    visited: frozenset[int],
) -> list[ClippingPath]:
    """Inspect a content stream and recursively invoked Form XObjects."""

    if depth > MAX_FORM_DEPTH:
        raise ValueError(
            f"Form XObject nesting exceeds the maximum depth of {MAX_FORM_DEPTH}"
        )

    results: list[ClippingPath] = []
    path_operators: list[str] = []
    pending_clip: str | None = None

    operations = _parse_stream(stream, reader)

    resources = _resolve(resources) or {}
    xobjects = _resolve(resources.get("/XObject", {})) or {}

    for operands, operator in operations:
        if operator in PATH_OPERATORS:
            path_operators.append(operator.decode("ascii"))
            continue

        if operator in CLIPPING_OPERATORS:
            pending_clip = operator.decode("ascii")
            continue

        # The clipping path takes effect when the current path is ended.
        if operator in PATH_END_OPERATORS:
            if pending_clip is not None:
                results.append(
                    ClippingPath(
                        operator=pending_clip,
                        path_operators=tuple(path_operators),
                        has_curves=any(
                            item in {"c", "v", "y"}
                            for item in path_operators
                        ),
                        source=source,
                        form_name=form_name,
                    )
                )

            pending_clip = None
            path_operators.clear()
            continue

        if operator in {b"q", b"Q"}:
            # The current path is not part of the saved graphics state.
            continue

        if operator == b"Do" and operands:
            name = str(operands[0])
            reference = xobjects.get(name)

            if reference is None:
                continue

            form = _resolve(reference)

            if form.get("/Subtype") != "/Form":
                continue

            form_id = getattr(reference, "idnum", None)

            if form_id is None:
                form_id = id(form)

            # Prevent recursive Form XObject cycles.
            if form_id in visited:
                continue

            bbox = form.get("/BBox")

            if bbox is not None:
                try:
                    bbox_values = tuple(float(value) for value in bbox)
                except (TypeError, ValueError):
                    bbox_values = ()

                if len(bbox_values) == 4:
                    results.append(
                        ClippingPath(
                            operator="BBox",
                            path_operators=(),
                            has_curves=False,
                            source=f"{source} -> Form XObject {name}",
                            form_name=name,
                        )
                    )

            nested_resources = _form_resources(form, resources)

            results.extend(
                _collect_operations(
                    form,
                    reader,
                    nested_resources,
                    source=f"{source} -> Form XObject {name}",
                    form_name=name,
                    depth=depth + 1,
                    visited=visited | {form_id},
                )
            )

    return results


def inspect_clipping_paths_from_reader(
    reader: PdfReader,
    page_number: int,
) -> tuple[ClippingPath, ...]:
    """Extract clipping metadata using an existing PDF reader."""

    if page_number < 1:
        raise ValueError("page_number must be at least 1")

    if reader.is_encrypted:
        raise ValueError("Encrypted PDFs are not supported by clipping inspection")

    if page_number > len(reader.pages):
        raise IndexError(f"Page {page_number} does not exist")

    page = reader.pages[page_number - 1]
    resources = _resolve(page.get("/Resources"))
    contents = page.get_contents()

    if contents is None:
        return ()

    results = _collect_operations(
        contents,
        reader,
        resources,
        source=f"page {page_number}",
        form_name=None,
        depth=0,
        visited=frozenset(),
    )

    return tuple(results)


def inspect_clipping_paths(
    pdf_path: str,
    page_number: int,
) -> tuple[ClippingPath, ...]:
    """Extract clipping metadata from a one-based PDF page number."""

    reader = PdfReader(pdf_path)

    try:
        return inspect_clipping_paths_from_reader(reader, page_number)
    finally:
        reader.close()
