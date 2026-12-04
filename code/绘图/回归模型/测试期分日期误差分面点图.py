"""比较四档回归在固定测试期不同日期场景的 MAE。"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 回归模型.不同日期误差分面点图 import DATE_GROUPS, build_figure
from 公共.绘图设置 import read_mae, save_png
from 回归模型.测试期回归MAE对照图 import METRICS, OUTPUT


FILENAME = "测试期四方案分日期误差点图.png"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, default=METRICS, help="回归测试指标表")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT, help="PNG 输出目录")
    args = parser.parse_args()
    metrics = read_mae(DATE_GROUPS, metrics_path=args.metrics)
    figure = build_figure(metrics, title="固定测试期不同日期的预测误差")
    save_png(figure, FILENAME, output_dir=args.output_dir)


if __name__ == "__main__":
    main()
