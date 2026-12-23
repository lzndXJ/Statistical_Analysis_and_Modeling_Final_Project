"""根据已保存的网络参数绘制有向图。"""

from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from 绘图设置 import INK, MUTED, plt
from 贝叶斯网络 import TARGET

NODES = {
    "direction":     (1.38, 3.27, "出入境方向"),
    "weekday":       (7.58, 3.27, "星期几"),
    TARGET:          (4.48, 4.95, "是否高客流"),
    "holiday":       (7.58, 4.95, "假期与补班"),
    "lag_2":         (4.48, 3.27, "两天前客流"),
    "mean_d2_d8":    (4.48, 2.03, "七天平均客流"),
    "lag_7":         (4.48, 0.79, "上周同日客流"),
    "control_point": (10.54, 3.27, "口岸"),
    "rain":          (10.54, 2.03, "降雨概率预报"),
}


def build_figure(graph):
    fig = plt.figure(figsize=(12, 6.8))
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 12), ylim=(-.4, 6.4))
    ax.axis("off")
    edges = [(u, v) for v, parents in graph.items() for u in parents]
    connected = {n for edge in edges for n in edge}
    direct = {v if u == TARGET else u for u, v in edges if TARGET in (u, v)}
    teal = "#006E69"
    ax.text(.34, 5.92, "高客流预警的贝叶斯网络", fontsize=20, weight="bold", va="center")
    ax.text(11.65, 5.92, f"训练期   /   爬山法 + BIC      {len(graph)} 个节点   ·   {len(edges)} 条边",
            fontsize=11, color=MUTED, ha="right", va="center")
    ax.plot([.34, 11.66], [5.56, 5.56], color="#D6DEE4", lw=1)
    ax.plot([9.07, 9.07], [.42, 5.28], color="#D6DEE4", lw=1)
    if set(graph) - connected == {"control_point", "rain"}:
        ax.text(10.54, 4.16, "本次未连边", fontsize=13, ha="center", color=MUTED)

    boxes = {}
    for key, (x, y, label) in NODES.items():
        fill, border, text_color = "#EFF5FB", "#6186A4", INK
        if key == TARGET:
            fill, border, text_color = teal, teal, "white"
        elif key in direct:
            fill, border, text_color = "#E4F5F1", teal, "#064F4C"
        elif key not in connected:
            fill, border, text_color = "#F6F7F9", "#AAB6C0", MUTED
        box = FancyBboxPatch((x-1.035, y-.32), 2.07, .64, boxstyle="round,pad=0.01,rounding_size=.1",
                             lw=1.2, ec=border, fc=fill)
        boxes[key] = ax.add_patch(box)
        ax.text(x, y, label, size=13, color=text_color, ha="center", va="center")
    for u, v in edges:
        ax.add_patch(FancyArrowPatch(NODES[u][:2], NODES[v][:2], patchA=boxes[u], patchB=boxes[v],
                                     arrowstyle="-|>", mutation_scale=16, lw=1.6, shrinkA=3, shrinkB=3,
                                     color=teal if TARGET in (u, v) else "#5B7692"))
    ax.text(.34, -.10, "绿色箭头与高客流节点相连。箭头表示条件概率的分解方向，不代表因果关系。",
            fontsize=10.5, color=MUTED)
    return fig
