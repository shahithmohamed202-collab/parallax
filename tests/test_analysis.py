from parallax import boxes_overlap, overlap_fraction


def test_boxes_overlap_for_intersecting_and_disjoint_boxes() -> None:
    assert boxes_overlap((0, 0, 10, 10), (5, 5, 15, 15))
    assert not boxes_overlap((0, 0, 10, 10), (10, 0, 15, 5))


def test_overlap_fraction_is_relative_to_target_area() -> None:
    assert overlap_fraction((0, 0, 10, 10), (5, 0, 15, 10)) == 0.5
    assert overlap_fraction((0, 0, 0, 10), (0, 0, 10, 10)) == 0
