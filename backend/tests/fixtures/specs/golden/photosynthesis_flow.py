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
        title = Text("Photosynthesis: light in, sugar out", font_size=36, weight=BOLD)
        _fit(title, 11.0, 0.72)
        title.to_edge(UP, buff=0.3)
        self.play(Write(title), run_time=2.0)
        m_leaf = Circle(radius=0.9 * 1.20, color=GREEN)
        _fit(m_leaf, 5.55, 3.05, True)
        m_leaf.move_to([0.00, -0.40, 0])
        _keep_in_frame(m_leaf)
        self.play(GrowFromCenter(m_leaf), run_time=2.0)
        m_leaf_lbl = Text("chloroplast", font_size=26, color=GREEN)
        _fit(m_leaf_lbl, 3.8, 0.65)
        m_leaf_lbl.next_to(m_leaf, DOWN, buff=0.3)
        _fit(m_leaf_lbl, 3.8, 0.65)
        _keep_in_frame(m_leaf_lbl)
        self.play(Write(m_leaf_lbl), run_time=2.0)
        m_inputs_txt = Text("sunlight + water + carbon dioxide", font_size=30, color=YELLOW)
        _fit(m_inputs_txt, 4.75, 3.45)
        m_inputs_txt.move_to([-2.65, -0.40, 0])
        _keep_in_frame(m_inputs_txt)
        self.play(Write(m_inputs_txt), run_time=2.0)
        m_in_arrow = link(m_inputs_txt, m_leaf, color=YELLOW)
        self.play(Create(m_in_arrow), run_time=2.0)
        self.play(m_leaf.animate.scale(1.15), run_time=0.5)
        self.play(m_leaf.animate.scale(1 / 1.15), run_time=0.5)
        self.wait(1.5)
        m_outputs_txt = Text("glucose + oxygen", font_size=30, color=TEAL)
        _fit(m_outputs_txt, 4.75, 3.45)
        m_outputs_txt.move_to([3.40, -0.40, 0])
        _keep_in_frame(m_outputs_txt)
        self.play(Write(m_outputs_txt), run_time=2.0)
        m_out_arrow = link(m_leaf, m_outputs_txt, color=TEAL)
        self.play(Create(m_out_arrow), run_time=2.0)
        self.play(Indicate(m_outputs_txt), run_time=2.0)
        m_o2_note = Text("released to air", font_size=26, color=WHITE)
        _fit(m_o2_note, 3.8, 0.65)
        m_o2_note.next_to(m_outputs_txt, DOWN, buff=0.3)
        _fit(m_o2_note, 3.8, 0.65)
        _keep_in_frame(m_o2_note)
        self.play(Write(m_o2_note), run_time=2.0)
        m_eq = MathTex("6CO_2 + 6H_2O \\rightarrow C_6H_{12}O_6 + 6O_2", font_size=44, color=WHITE)
        _fit(m_eq, 8.55, 1.05)
        m_eq.move_to([0.00, -0.70, 0])
        _keep_in_frame(m_eq)
        self.play(Write(m_eq), run_time=2.0)
        m_eq_t = MathTex("\\text{light energy} \\rightarrow \\text{chemical energy}", font_size=44)
        _fit(m_eq_t, 8.55, 1.05)
        m_eq_t.move_to(m_eq)
        _keep_in_frame(m_eq_t)
        self.play(Transform(m_eq, m_eq_t), run_time=2.0)
        self.play(Circumscribe(m_eq), run_time=2.0)
        self.wait(2.0)
        self.play(FadeOut(VGroup(m_eq, m_in_arrow, m_inputs_txt, m_leaf, m_leaf_lbl, m_o2_note, m_out_arrow, m_outputs_txt)), run_time=1.0)
        self.wait(0.3)
        m_ax = Axes(x_range=[0.0, 10.0, 2.0], y_range=[0.0, 5.0, 1.0], x_length=4.75, y_length=3.45, axis_config={"include_tip": True, "stroke_width": 2})
        m_ax.move_to([-3.40, -0.40, 0])
        _keep_in_frame(m_ax)
        self.play(Create(m_ax), run_time=2.0)
        m_rate = m_ax.plot(lambda x: 5*(1-exp(-0.5*x)), color=YELLOW)
        m_rate.set_stroke(width=4)
        self.play(FadeIn(m_rate), run_time=2.0)
        m_yield_bars = BarChart(values=[1.00, 2.50, 3.80, 4.40], bar_names=['1', '2', '3', '4'], bar_colors=[GREEN] * 4, bar_width=0.5)
        _fit(m_yield_bars, 4.75, 3.45)
        m_yield_bars.move_to([3.40, -0.40, 0])
        _keep_in_frame(m_yield_bars)
        self.play(Create(m_yield_bars), run_time=2.0)
        self.play(m_yield_bars.animate.move_to([1.00, 1.30, 0]), run_time=1.50)
        _keep_in_frame(m_yield_bars)
        self.play(FadeOut(m_yield_bars), run_time=1.5)
        self.wait(1.0)
