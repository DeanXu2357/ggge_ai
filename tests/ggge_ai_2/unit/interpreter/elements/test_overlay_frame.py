import pytest

from ggge_ai_2.interpreter.elements.overlay_frame import has_overlay_frame, overlay_frame_score
from tests.ggge_ai_2.dataset import Case, cases, load_image

RULED = [case for case in cases() if case.elements.get("overlay_frame") is not None]


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_overlay_frame_matches_the_ruling(case: Case) -> None:
    image = load_image(case)

    assert has_overlay_frame(image) is (case.elements["overlay_frame"] == "present"), (
        overlay_frame_score(image)
    )
