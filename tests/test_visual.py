import cv2
import numpy as np

from vrpa.healers.vision import draw_marks
from vrpa.healers.visual import appearance_sim, region_of


def button(text="Sign in", bg=60, fg=255, w=120, h=40):
    img = np.full((h, w), 230, np.uint8)
    cv2.rectangle(img, (2, 2), (w - 3, h - 3), bg, -1)
    cv2.putText(img, text, (10, h // 2 + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, fg, 1, cv2.LINE_AA)
    return img


def test_same_image_matches():
    a = button()
    assert appearance_sim(a, a.copy()) > 0.99


def test_resized_copy_still_matches():
    a = button()
    b = cv2.resize(a, (132, 44))
    assert appearance_sim(a, b) > 0.8


def test_inverted_button_scores_low():
    primary = button(bg=60, fg=255)
    secondary = button(bg=250, fg=20)
    assert appearance_sim(primary, secondary) < 0.3


def test_flat_regions_compare_levels():
    assert appearance_sim(np.full((30, 200), 255, np.uint8), np.full((30, 200), 250, np.uint8)) > 0.95
    assert appearance_sim(np.full((30, 200), 255, np.uint8), np.full((30, 200), 0, np.uint8)) < 0.05


def test_region_of_clips_and_skips_offscreen():
    shot = np.zeros((100, 200), np.uint8)
    assert region_of(shot, {"x": 190, "y": 90, "w": 50, "h": 50}).shape == (10, 10)
    assert region_of(shot, {"x": 300, "y": 10, "w": 20, "h": 20}) is None


def test_draw_marks_outlines_boxes():
    shot = np.full((200, 300, 3), 255, np.uint8)
    out = draw_marks(shot, [(1, {"x": 50, "y": 60, "w": 80, "h": 30})])
    assert tuple(out[60, 90]) == (40, 40, 220)  # top edge of the box is red
    assert (shot == 255).all()  # input left untouched
