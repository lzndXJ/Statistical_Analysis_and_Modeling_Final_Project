"""Add the target day's significant-rain forecast to the logistic classifier."""

from 逻辑回归公共模块 import fit_and_predict
from 预警评价 import run_single_scheme

SCHEME = "逻辑回归"


def predict(_training, fitting, validation):
    return fit_and_predict(fitting, validation, rain=True)


if __name__ == "__main__":
    run_single_scheme(predict, SCHEME)
