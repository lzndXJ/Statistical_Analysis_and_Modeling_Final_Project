"""Allow each port and direction to have its own weekday effects."""

from 逻辑回归公共模块 import fit_and_predict
from 预警评价 import run_single_scheme

SCHEME = "加入星期交互"


def predict(_training, fitting, validation):
    return fit_and_predict(fitting, validation, rain=True, weekday_interaction=True)


if __name__ == "__main__":
    run_single_scheme(predict, SCHEME)
