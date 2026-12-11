from manim import *
from math import sin, cos, tan, exp, log, sqrt, pi
e = exp(1)


def _fit(m, max_width, max_height, fill=False):
    if m.width > max_width:
        m.scale_to_fit_width(max_width)
    if m.height > max_height:
        m.scale_to_fit_height(max_height)
    if fill:
        s = min(max_width / m.width, max_height / m.height)
        if s > 1.0:
            m.scale(s)
    return m


def _keep_in_frame(m):
    left, right, bottom, top = -6.75, 6.75, -2.5, 2.1
    dx = left - m.get_left()[0] if m.get_left()[0] < left else 0
    if m.get_right()[0] + dx > right:
        dx += right - (m.get_right()[0] + dx)
    dy = bottom - m.get_bottom()[1] if m.get_bottom()[1] < bottom else 0
    if m.get_top()[1] + dy > top:
        dy += top - (m.get_top()[1] + dy)
    m.shift([dx, dy, 0])
    return m


def link(a, b, color=GREY_B):
    ca, cb = a.get_center(), b.get_center()
    if abs(cb[0] - ca[0]) >= abs(cb[1] - ca[1]):
        right = cb[0] > ca[0]
        return Arrow(a.get_edge_center(RIGHT if right else LEFT), b.get_edge_center(LEFT if right else RIGHT), buff=0.15, stroke_width=3, color=color)
    up = cb[1] > ca[1]
    return Arrow(a.get_edge_center(UP if up else DOWN), b.get_edge_center(DOWN if up else UP), buff=0.15, stroke_width=3, color=color)


class VideoScene(Scene):
    def construct(self):
        self.camera.background_color = "#1c1c1c"
        title = Text("Archimedes' principle", font_size=36, weight=BOLD)
        _fit(title, 11.0, 0.72)
        title.to_edge(UP, buff=0.3)
        self.play(Write(title), run_time=2.0)
        m_water = Square(side_length=1.6 * 3.50, color=BLUE)
        _fit(m_water, 5.55, 3.05, True)
        m_water.move_to([0.00, 0.00, 0])
        _keep_in_frame(m_water)
        self.play(FadeIn(m_water), run_time=2.0)
        m_block = Square(side_length=1.6 * 2.00, color=BLUE)
        _fit(m_block, 13.50, 7.00)
        m_block.move_to([-3.40, 0.00, 0])
        _keep_in_frame(m_block)
        self.play(FadeIn(m_block), run_time=2.0)
        m_arrow1 = Arrow(ORIGIN, UP * 2.0 * 0.80, color=RED, buff=0, stroke_width=4, max_tip_length_to_length_ratio=0.35)
        _fit(m_arrow1, 13.50, 7.00)
        m_arrow1.move_to([-4.47, 0.00, 0])
        _keep_in_frame(m_arrow1)
        self.play(FadeIn(m_arrow1), run_time=2.0)
        self.play(Rotate(m_arrow1, angle=TAU * -0.25), run_time=1.00, rate_func=linear)
        m_arrow2 = Arrow(ORIGIN, UP * 2.0 * 0.80, color=RED, buff=0, stroke_width=4, max_tip_length_to_length_ratio=0.35)
        _fit(m_arrow2, 13.50, 7.00)
        m_arrow2.move_to([-2.33, 0.00, 0])
        _keep_in_frame(m_arrow2)
        self.play(FadeIn(m_arrow2), run_time=2.0)
