"""比较四种预警方案在固定测试期各场景的高客流报中率。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 分类模型.不同场景高客流报中率点图 import build_figure
from 公共.绘图设置 import save_png, set_style
from 公共.预警绘图设置 import alert_matrix, validation_parser
from 分类四方案最终对照 import test_predictions
from 分类模型.测试期分类F2对照图 import OUTPUT


FILENAME = "测试期不同场景高客流报中率点图.png"


def main():
    parser = validation_parser(__doc__)
    parser.set_defaults(output_dir=OUTPUT)
    args = parser.parse_args()
    test, predictions = test_predictions(args.evaluation_dir)
    set_style()
    save_png(build_figure(test, alert_matrix(predictions), period="测试期"), FILENAME,
             output_dir=args.output_dir)


if __name__ == "__main__":
    main()
