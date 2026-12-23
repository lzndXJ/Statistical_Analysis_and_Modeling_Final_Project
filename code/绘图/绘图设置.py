"""报告图形共用字体、配色与导出设置。"""

from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib

from 公共模块.文件读写 import FIG, publish_artifact

matplotlib.use("Agg")
from matplotlib import pyplot as plt

INK = "#172536"
MUTED = "#465669"


def set_style():
    plt.rcParams.update({
        "font.sans-serif": ["Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "DejaVu Sans"],
        "font.size": 11,
        "axes.unicode_minus": False,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#CDD6E0",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "grid.color": "#E3EAF1",
        "grid.linewidth": 0.8,
        "text.color": INK,
        "figure.facecolor": "white",
    })


def save_png(figure, filename, *, output_dir=FIG):
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_dir) as staging:
            path = Path(staging) / filename
            figure.savefig(path, dpi=220)
            publish_artifact(path, output_dir)
    finally:
        plt.close(figure)
    print(filename)
