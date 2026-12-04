"""Run a conservative benchmark against the generated PDF fixture manifest."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from parallax import inspect_pdf

FIXTURE_DIR = ROOT / "fixtures" / "generated"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"
REPORT_DIR = ROOT / "reports"
REPORT_PATH = REPORT_DIR / "fixture_benchmark.json"

# None means the current implementation cannot independently verify the
# semantic property. These are reported as NOT ASSESSED, never as passes.
UNASSESSABLE = {
    "possible_ocr_layer": (
        "Invisible text is detected, but OCR purpose/alignment is not classified."
    ),
    "partial_transparency": (
        "Soft-mask metadata is detected; individual pixel opacity is not measured."
    ),
}


def observations_of(result: Any, kind: str) -> list[Any]:
    return [item for item in result.observations if item.kind == kind]


def has_overlap(result: Any, object_kind: str) -> bool:
    for item in observations_of(result, "possible_later_object_overlap"):
        measured = item.evidence.measured_value
        if isinstance(measured, dict) and measured.get("object_kind") == object_kind:
            return True
    return False


def property_detected(result: Any, property_name: str) -> bool | None:
    pages = result.pages
    if property_name in UNASSESSABLE:
        return None

    if property_name == "visible_text":
        return any(span.text.strip() for page in pages for span in page.text_spans)
    if property_name == "white_on_white_text":
        return (
            bool(observations_of(result, "white_text_color"))
            and bool(observations_of(result, "low_contrast_text"))
        )
    if property_name == "tiny_text":
        return bool(observations_of(result, "very_small_text"))
    if property_name == "text_under_opaque_shape":
        return has_overlap(result, "drawing")
    if property_name == "off_page_text":
        return bool(observations_of(result, "text_outside_page"))
    if property_name in {"invisible_render_mode", "invisible_text_layer"}:
        return bool(observations_of(result, "invisible_text_rendering"))
    if property_name == "zero_width_unicode":
        return bool(observations_of(result, "zero_width_unicode"))
    if property_name == "text_under_image":
        return has_overlap(result, "image")
    if property_name in {"image_with_soft_mask", "soft_mask_transparency"}:
        return bool(observations_of(result, "image_with_soft_mask"))
    if property_name == "explicit_clipping_path":
        return any(
            clipping.operator in {"W", "W*"}
            for page in pages
            for clipping in page.clipping_paths
        )
    if property_name == "rectangular_clipping":
        return any(
            clipping.operator in {"W", "W*"}
            and "re" in clipping.path_operators
            and not clipping.has_curves
            for page in pages
            for clipping in page.clipping_paths
        )
    if property_name == "curved_clipping":
        return any(
            clipping.operator in {"W", "W*"} and clipping.has_curves
            for page in pages
            for clipping in page.clipping_paths
        )
    if property_name == "form_xobject":
        return any(page.form_xobjects for page in pages)
    if property_name == "form_bbox_clipping":
        return any(
            clipping.operator == "BBox" and clipping.form_name
            for page in pages
            for clipping in page.clipping_paths
        )

    raise ValueError(f"No benchmark mapping defined for property: {property_name}")


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    fixture_results: list[dict[str, Any]] = []
    passed = failed = not_assessed = 0

    for fixture in manifest["fixtures"]:
        filename = fixture["file"]
        pdf_path = FIXTURE_DIR / filename
        result = inspect_pdf(pdf_path)

        checks: list[dict[str, Any]] = []
        for expected in fixture["expected_properties"]:
            detected = property_detected(result, expected)
            if detected is None:
                status = "NOT ASSESSED"
                explanation = UNASSESSABLE[expected]
                not_assessed += 1
            elif detected:
                status = "PASS"
                explanation = "Expected property was found."
                passed += 1
            else:
                status = "FAIL"
                explanation = "Expected property was not found."
                failed += 1

            checks.append(
                {
                    "property": expected,
                    "status": status,
                    "explanation": explanation,
                }
            )

        unexpected_observations = [
            {
                "kind": item.kind,
                "severity": item.severity,
                "text": item.evidence.text,
            }
            for item in result.observations
        ]

        fixture_results.append(
            {
                "file": filename,
                "description": fixture["description"],
                "checks": checks,
                "observed_kinds": sorted({item.kind for item in result.observations}),
                "observation_count": len(result.observations),
                "observations": unexpected_observations,
            }
        )

    # The clean fixture is a dedicated negative-control check.
    clean_result = next(
        (item for item in fixture_results if item["file"] == "clean_visible.pdf"),
        None,
    )
    clean_baseline_pass = (
        clean_result is not None and clean_result["observation_count"] == 0
    )

    report = {
        "project": manifest.get("project", "Parallax"),
        "benchmark_type": "controlled synthetic PDF fixtures",
        "warning": (
            "These results measure only the included fixtures. They are not "
            "real-world accuracy, precision, recall, or security guarantees."
        ),
        "summary": {
            "fixtures_tested": len(fixture_results),
            "property_checks_passed": passed,
            "property_checks_failed": failed,
            "property_checks_not_assessed": not_assessed,
            "clean_baseline_no_observations": clean_baseline_pass,
        },
        "fixtures": fixture_results,
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print("Parallax synthetic fixture benchmark")
    print("=" * 40)
    print(f"Fixtures tested:       {len(fixture_results)}")
    print(f"Property checks passed: {passed}")
    print(f"Property checks failed: {failed}")
    print(f"Not assessed:           {not_assessed}")
    print(
        "Clean baseline:        "
        + ("PASS" if clean_baseline_pass else "FAIL")
    )
    print(f"\nDetailed JSON report: {REPORT_PATH}")

    for fixture in fixture_results:
        statuses = ", ".join(
            f'{check["property"]}: {check["status"]}'
            for check in fixture["checks"]
        )
        print(f'\n{fixture["file"]}: {statuses}')

    return 1 if failed or not clean_baseline_pass else 0


if __name__ == "__main__":
    raise SystemExit(main())
