"""复现香港陆路口岸客流分析的命令行入口。"""

import argparse
from importlib import import_module
import os
from pathlib import Path
import subprocess
import sys

from threadpoolctl import threadpool_limits

CODE = Path(__file__).resolve().parent


def configure_paths():
    """公共模块与数据准备按包名导入，其余目录保留各方案的模块名。"""
    if str(CODE) not in sys.path:
        sys.path.insert(0, str(CODE))
    for folder in ("探索分析", "回归建模", "分类建模", "模型评估", "绘图"):
        path = str(CODE / folder)
        if path not in sys.path:
            sys.path.insert(0, path)


def check():
    for name in ("clean_passenger", "build_holidays", "merge_traffic_calendar"):
        subprocess.run([sys.executable, "-B", "-X", "utf8",
                        str(CODE / "数据准备" / (name + ".py")), "--check"], check=True)


def run(command):
    if command in ("all", "check"):
        check()
    if command in ("all", "eda"):
        import 描述统计
        import 相关分析
        import 方差分析
        描述统计.main()
        相关分析.main()
        方差分析.main()
    if command in ("all", "train", "evaluate"):
        import 综合评估
        if command != "evaluate":
            综合评估.train_regression()
            综合评估.alerts.train()
        if command != "train":
            综合评估.evaluate_test()
    if command == "search":
        import 候选配置检验
        候选配置检验.main()
    if command in ("all", "figures", "directions"):
        import 绘图设置
        绘图设置.set_style()
        if command == "directions":
            import 分方向回放
            分方向回放.main()
        else:
            import 探索分析图
            import 模型比较图
            探索分析图.main()
            模型比较图.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="all", choices=(
        "check", "eda", "train", "evaluate", "figures", "directions", "search", "all",
    ))
    args = parser.parse_args()
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[var] = "1"
    configure_paths()
    sys.dont_write_bytecode = True
    # 先加载数值库，再统一限制 BLAS 和 OpenMP 的线程数。
    for package in ("numpy", "scipy.linalg", "sklearn"):
        import_module(package)
    with threadpool_limits(limits=1):
        run(args.command)
