from app.pipeline.icons import ICONS_DIR, ICON_NAMES


def test_icons_have_no_bounding_box_path():
    """Manim strokes the invisible 24x24 Tabler path, which frames every icon in a square."""
    framed = [name for name in ICON_NAMES if "M0 0h24v24H0z" in (ICONS_DIR / f"{name}.svg").read_text()]
    assert framed == []
