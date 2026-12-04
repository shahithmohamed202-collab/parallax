from __future__ import annotations

import math
import random
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

import parallax.inspector as inspector_module
from parallax import AnalysisOptions, PdfInspectionError, inspect_pdf
from parallax.visibility import render_page


def _write_pdf(path: Path, configure, *, width: float = 500, height: float = 400) -> Path:
    document = pymupdf.open()
    page = document.new_page(width=width, height=height)
    configure(page)
    document.save(path)
    document.close()
    return path


def _png_bytes(image: Image.Image) -> bytes:
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def _empty_pdf(path: Path) -> Path:
    """Write a valid PDF page tree with zero page children."""

    chunks = [b"%PDF-1.4\n"]
    offsets: list[int] = []
    for number, body in (
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [] /Count 0 >>"),
    ):
        offsets.append(sum(map(len, chunks)))
        chunks.append(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = sum(map(len, chunks))
    chunks.append(b"xref\n0 3\n0000000000 65535 f \n")
    chunks.extend(f"{offset:010} 00000 n \n".encode() for offset in offsets)
    chunks.append(
        f"trailer\n<< /Size 3 /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    path.write_bytes(b"".join(chunks))
    return path


def test_gradient_text_checks_local_characters_not_span_median(tmp_path: Path) -> None:
    gradient = Image.new("RGB", (420, 100))
    pixels = gradient.load()
    for x in range(gradient.width):
        value = round(255 * x / (gradient.width - 1))
        for y in range(gradient.height):
            pixels[x, y] = (value, value, value)
    image_data = _png_bytes(gradient)

    path = _write_pdf(
        tmp_path / "gradient.pdf",
        lambda page: (
            page.insert_image(pymupdf.Rect(40, 50, 460, 150), stream=image_data),
            page.insert_text((55, 105), "Adversarial sample", fontsize=24, color=(0.7, 0.7, 0.7)),
        ),
    )
    result = inspect_pdf(path)
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    measured = finding.evidence.measured_value
    assert measured["contrast_ratio"] < 3
    assert measured["median_character_contrast_ratio"] > 3
    assert measured["low_contrast_character_count"] > 0
    assert finding.severity == "info"
    assert measured["background_luminance_spread"] > 0.08


def test_photo_like_background_is_reported_with_uncertainty(tmp_path: Path) -> None:
    backdrop = Image.new("RGB", (420, 100))
    pixels = backdrop.load()
    rng = random.Random(1729)
    for x in range(420):
        for y in range(100):
            noise = rng.randint(-16, 16)
            luminance = 120 + 85 * math.sin(x / 45) + 35 * math.sin(y / 8) + noise
            pixels[x, y] = (
                max(0, min(255, round(luminance))),
                max(0, min(255, round(luminance * 0.9 + 10))),
                max(0, min(255, round(luminance * 0.8 + 25))),
            )
    image_data = _png_bytes(backdrop)
    path = _write_pdf(
        tmp_path / "photo-like.pdf",
        lambda page: (
            page.insert_image(pymupdf.Rect(40, 50, 460, 150), stream=image_data),
            page.insert_text((55, 105), "Photographic backdrop", fontsize=24, color=(0.5, 0.5, 0.5)),
        ),
    )
    result = inspect_pdf(path)
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    assert finding.severity == "info"
    assert finding.evidence.measured_value["background_luminance_spread"] > 0.08
    assert "image texture" in finding.limitations


def test_white_black_black_white_and_colored_backgrounds(tmp_path: Path) -> None:
    def inspect_background(name: str, background: tuple[float, float, float] | None, foreground):
        def configure(page):
            if background is not None:
                page.draw_rect(
                    pymupdf.Rect(30, 45, 470, 145),
                    color=background,
                    fill=background,
                    overlay=False,
                )
            page.insert_text((45, 105), name, fontsize=24, color=foreground)

        return inspect_pdf(_write_pdf(tmp_path / f"{name}.pdf", configure))

    white_on_black = inspect_background("white-black", (0, 0, 0), (1, 1, 1))
    black_on_white = inspect_background("black-white", None, (0, 0, 0))
    white_on_blue = inspect_background("white-blue", (0.1, 0.35, 0.7), (1, 1, 1))
    assert not any(item.kind == "low_contrast_text" for item in white_on_black.observations)
    assert not any(item.kind == "low_contrast_text" for item in black_on_white.observations)
    assert not any(item.kind == "low_contrast_text" for item in white_on_blue.observations)


def test_neighboring_glyphs_do_not_replace_character_local_background(tmp_path: Path) -> None:
    def configure(page):
        page.insert_text((50, 100), "PALE", fontsize=22, color=(0.9, 0.9, 0.9))
        width = pymupdf.Font("helv").text_length("PALE", fontsize=22)
        page.insert_text((50 + width + 2, 100), "DARK", fontsize=22, color=(0, 0, 0))

    result = inspect_pdf(_write_pdf(tmp_path / "neighbors.pdf", configure))
    findings = [item for item in result.observations if item.kind == "low_contrast_text"]
    assert len(findings) == 1
    assert findings[0].evidence.text == "PALE"


def test_tiny_anti_aliased_text_keeps_a_local_contrast_signal(tmp_path: Path) -> None:
    path = _write_pdf(
        tmp_path / "tiny-gray.pdf",
        lambda page: page.insert_text((40, 100), "Tiny gray", fontsize=0.6, color=(0.9, 0.9, 0.9)),
    )
    result = inspect_pdf(path)
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    assert finding.evidence.measured_value["contrast_ratio"] < 3
    assert finding.evidence.measured_value["sampled_character_count"] > 0


@pytest.mark.parametrize(
    ("mode", "expected_count"),
    [
        ("opaque", 1),
        ("transparent", 0),
        ("semi-transparent", 1),
        ("partial", 1),
        ("image", 1),
        ("before", 0),
        ("multiple", 2),
    ],
)
def test_occlusion_order_opacity_and_extent(
    tmp_path: Path, mode: str, expected_count: int
) -> None:
    image_data = _png_bytes(Image.new("RGB", (150, 50), "white"))

    def configure(page):
        if mode == "before":
            page.draw_rect(
                pymupdf.Rect(45, 65, 220, 110),
                fill=(1, 1, 1),
                color=None,
                overlay=False,
            )
        page.insert_text((50, 100), "TARGET TEXT", fontsize=20)
        if mode in {"opaque", "transparent", "semi-transparent", "partial", "multiple"}:
            rectangle = (48, 65, 110, 110) if mode == "partial" else (45, 65, 220, 110)
            page.draw_rect(
                pymupdf.Rect(*rectangle),
                color=None,
                fill=(1, 1, 1),
                fill_opacity=(
                    0 if mode == "transparent" else 0.35 if mode == "semi-transparent" else 1
                ),
                overlay=True,
            )
        if mode in {"image", "multiple"}:
            page.insert_image(
                pymupdf.Rect(60, 65, 210, 115), stream=image_data, overlay=True
            )

    result = inspect_pdf(_write_pdf(tmp_path / f"{mode}.pdf", configure, width=300, height=200))
    findings = [item for item in result.observations if item.kind == "possible_later_object_overlap"]
    assert len(findings) == expected_count
    for finding in findings:
        measured = finding.evidence.measured_value
        assert measured["object_paint_order"] > measured["text_paint_order"]
        assert finding.evidence.overlap_fraction is not None
        assert "complete coverage were not established" in finding.interpretation
    if mode == "partial":
        assert 0 < findings[0].evidence.overlap_fraction < 1
    if mode == "opaque":
        # The final raster contains the white cover, so its pixels do not prove
        # whether the original glyphs were visible before the object was painted.
        assert not any(item.kind == "low_contrast_text" for item in result.observations)
    if mode == "transparent":
        assert result.pages[0].drawings[0].details["fill_opacity"] == 0
    if mode == "semi-transparent":
        assert findings[0].evidence.measured_value["object_opacity"] == pytest.approx(0.35)


def test_image_instances_keep_their_individual_paint_orders(tmp_path: Path) -> None:
    red = _png_bytes(Image.new("RGB", (100, 50), "red"))
    blue = _png_bytes(Image.new("RGB", (100, 50), "blue"))

    def configure(page):
        rect = pymupdf.Rect(30, 50, 250, 150)
        page.insert_image(rect, stream=red, overlay=True)
        page.insert_text((50, 100), "Middle", fontsize=20)
        page.insert_image(rect, stream=blue, overlay=True)

    result = inspect_pdf(_write_pdf(tmp_path / "images-around-text.pdf", configure, width=300, height=200))
    assert [image.paint_order for image in result.pages[0].images] == [0, 2]
    findings = [item for item in result.observations if item.kind == "possible_later_object_overlap"]
    assert len(findings) == 1
    assert findings[0].evidence.measured_value["object_paint_order"] == 2


def test_repeated_text_matches_one_trace_each(tmp_path: Path) -> None:
    def configure(page):
        page.insert_text((40, 80), "REPEAT", fontsize=18)
        page.insert_text((40, 180), "REPEAT", fontsize=18, render_mode=3)

    result = inspect_pdf(_write_pdf(tmp_path / "repeated.pdf", configure, width=300, height=250))
    assert [span.rendering_types for span in result.pages[0].text_spans] == [(0,), (3,)]
    assert [span.paint_orders for span in result.pages[0].text_spans] == [(0,), (1,)]
    hidden = [item for item in result.observations if item.kind == "invisible_text_rendering"]
    assert len(hidden) == 1
    assert hidden[0].evidence.bbox == result.pages[0].text_spans[1].bbox


def test_overprinted_visible_and_invisible_spans_keep_distinct_traces(tmp_path: Path) -> None:
    def configure(page):
        page.insert_text((40, 80), "OVERPRINT", fontsize=18)
        page.insert_text((40, 80), "OVERPRINT", fontsize=18, render_mode=3)

    result = inspect_pdf(
        _write_pdf(tmp_path / "overprinted.pdf", configure, width=300, height=200)
    )
    assert [span.rendering_types for span in result.pages[0].text_spans] == [(0,), (3,)]
    assert len([item for item in result.observations if item.kind == "invisible_text_rendering"]) == 1


def test_empty_multi_page_and_no_text_pdfs(tmp_path: Path) -> None:
    empty = inspect_pdf(_empty_pdf(tmp_path / "empty.pdf"))
    assert empty.pages == ()
    assert empty.observations == ()

    def configure_multi(document):
        document.new_page(width=300, height=200)
        document.new_page(width=300, height=200).insert_text((20, 50), "Second page")
        document.new_page(width=300, height=200).insert_text((20, 50), "Third page")

    document = pymupdf.open()
    configure_multi(document)
    path = tmp_path / "multi.pdf"
    document.save(path)
    document.close()
    result = inspect_pdf(path)
    assert len(result.pages) == 3
    assert [page.page_number for page in result.pages] == [1, 2, 3]

    blank = _write_pdf(tmp_path / "blank.pdf", lambda _page: None)
    blank_result = inspect_pdf(blank)
    assert len(blank_result.pages) == 1
    assert blank_result.pages[0].text_spans == ()
    assert blank_result.observations == ()


def test_password_protected_pdf_closes_document_after_rejection(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "encrypted.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    document.close()

    opened = []
    real_open = pymupdf.open

    def tracking_open(*args, **kwargs):
        result = real_open(*args, **kwargs)
        opened.append(result)
        return result

    monkeypatch.setattr(inspector_module.pymupdf, "open", tracking_open)
    with pytest.raises(PdfInspectionError, match="password-protected"):
        inspect_pdf(path)
    assert opened and opened[0].is_closed


def test_render_pixel_cap_is_exact_for_regular_and_huge_pages(tmp_path: Path) -> None:
    options = AnalysisOptions(max_render_pixels=1_000)
    for width, height in ((595, 842), (100_000, 100_000)):
        path = _write_pdf(
            tmp_path / f"large-{width}.pdf",
            lambda _page: None,
            width=width,
            height=height,
        )
        document = pymupdf.open(path)
        pixmap, _scale = render_page(document[0], options)
        assert pixmap.width * pixmap.height <= options.max_render_pixels
        document.close()
        assert len(inspect_pdf(path, options=options).pages) == 1


def test_rotated_and_cropped_pages_align_text_and_render_coordinates(tmp_path: Path) -> None:
    def configure_rotated(page):
        page.insert_text((30, 60), "Rotated low contrast", fontsize=18, color=(0.95, 0.95, 0.95))
        page.set_rotation(90)

    rotated = inspect_pdf(
        _write_pdf(tmp_path / "rotated.pdf", configure_rotated, width=300, height=200)
    )
    assert rotated.pages[0].width == 200
    assert rotated.pages[0].height == 300
    assert any(item.kind == "low_contrast_text" for item in rotated.observations)

    def configure_crop(page):
        page.insert_text((80, 90), "Cropped low contrast", fontsize=18, color=(0.95, 0.95, 0.95))
        page.set_cropbox(pymupdf.Rect(50, 50, 450, 450))

    cropped = inspect_pdf(_write_pdf(tmp_path / "crop.pdf", configure_crop, width=500, height=500))
    assert cropped.pages[0].rect == (0.0, 0.0, 400.0, 400.0)
    assert any(item.kind == "low_contrast_text" for item in cropped.observations)


def test_many_spans_and_failure_close_are_bounded(tmp_path: Path, monkeypatch) -> None:
    def configure_many(page):
        for index in range(120):
            page.insert_text((20, 20 + index * 10), f"row {index}", fontsize=7)

    many = inspect_pdf(
        _write_pdf(tmp_path / "many.pdf", configure_many, width=300, height=1_250),
        options=AnalysisOptions(max_render_pixels=200_000),
    )
    assert len(many.pages[0].text_spans) >= 100

    document = pymupdf.open()
    for index in range(3):
        document.new_page(width=300, height=200).insert_text((20, 50), f"page {index}")
    path = tmp_path / "failure.pdf"
    document.save(path)
    document.close()

    opened = []
    real_open = pymupdf.open

    def tracking_open(*args, **kwargs):
        result = real_open(*args, **kwargs)
        opened.append(result)
        return result

    real_render = inspector_module.render_page
    calls = []

    def fail_second_page(page, options):
        calls.append(page.number)
        if page.number == 1:
            raise RuntimeError("injected page failure")
        return real_render(page, options)

    monkeypatch.setattr(inspector_module.pymupdf, "open", tracking_open)
    monkeypatch.setattr(inspector_module, "render_page", fail_second_page)
    with pytest.raises(PdfInspectionError, match="page 2"):
        inspect_pdf(path)
    assert calls == [0, 1]
    assert opened and opened[0].is_closed
