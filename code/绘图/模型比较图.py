"""回归比较、残差诊断和预警方案的区分能力。"""

import numpy as np
import pandas as pd
from matplotlib.ticker import PercentFormatter
from sklearn.metrics import auc, roc_curve

from 公共模块.文件读写 import CLS_MODELS, EVAL, REG, load
from 公共模块.数据与特征 import fitting_sample, prepare_train_validation
from 公共模块.项目配置 import HIGH_PSR_LABEL, HIGH_PSR_SCOPE
from 绘图设置 import INK, MUTED, plt, save_png
from 贝叶斯网络结构图 import build_figure as network_figure
from 分类模型对照 import SCHEMES as METHODS, SELECTED, validation_predictions
import 星期交互降雨回归 as regression
from 回归模型对照 import load_parameters

SCHEMES = tuple(method.SCHEME for method in METHODS)
NAMES = ("朴素贝叶斯", "逻辑回归", "贝叶斯网络", "误差分布模型")
TEAL, BLUE, GOLD = "#00796C", "#1265A2", "#B6541D"
COLORS = ("#607488", BLUE, "#AB6018", TEAL)
REG_NAMES = ["历史客流", "加入假期", "加入预报", "加入星期交互", "再修正节前出境"]
REG_COLORS = ["#94A4B6", "#70859A", "#526C84", BLUE, TEAL]
STYLES = ("--", "-.", ":", "-")


def build_figure(rows, predictions):
    if tuple(run.scheme for run, _ in predictions) != SCHEMES:
        raise ValueError("预警方案与图例顺序不一致")
    actual = rows["actual_high"].to_numpy(dtype=bool)
    figure = plt.figure(figsize=(11.6, 6.45))
    figure.text(.055, .926, "四种预警方案的 ROC 曲线", fontsize=18, weight="bold")
    figure.text(.055, .868, f"验证期  {rows.date.min():%Y-%m-%d} 至 {rows.date.max():%Y-%m-%d}"
                f"     /     {len(rows):,} 条记录，其中 {actual.sum()} 条为高客流", color=MUTED)
    ax = figure.add_axes([.075, .135, .39, .665])
    ax.plot([0, 1], [0, 1], color="#9CAAB6", lw=1.2, linestyle=(0, (4, 4)))
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="误报率", ylabel="召回率")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid()
    info = figure.add_axes([.51, .13, .455, .68], xlim=(0, 1), ylim=(0, 1))
    info.axis("off")
    for x, title in ((0, "方案"), (.60, "AUC"), (.80, "误报率"), (.995, "召回率")):
        info.text(x, .915, title, ha="right" if x else "left", color=MUTED)
    for i, (run, cutoff) in enumerate(predictions):
        fpr, tpr, thresholds = roc_curve(actual, run.probabilities, drop_intermediate=False)
        area = auc(fpr, tpr)
        # ROC 按概率从大到小列出同分组，取保存门槛下最后一个达到要求的组。
        idx = np.flatnonzero(thresholds >= cutoff)[-1]
        x, y = fpr[idx], tpr[idx]
        chosen = run.scheme == SELECTED
        color, style = COLORS[i], STYLES[i]
        ax.plot(fpr, tpr, color=color, ls=style, lw=2.3 if chosen else 1.8, clip_on=False)
        if chosen:
            ax.scatter(x, y, s=90, color=color, edgecolor="white", linewidth=1.25, zorder=5)
        line = .813 - i * .135
        info.axhline(line + .070, color="#DFE5EA", lw=.9)
        info.plot([.005, .105], [line, line], lw=2.3, ls=style, color=color)
        kwargs = dict(va="center", color=color if chosen else INK, weight="bold" if chosen else "normal")
        info.text(.132, line, NAMES[i], **kwargs)
        for xpos, value in ((.60, f"{area:.4f}"), (.80, f"{x:.2%}"), (.995, f"{y:.2%}")):
            info.text(xpos, line, value, ha="right", **kwargs)
    info.axhline(.338, color="#DFE5EA", lw=.9)
    info.text(.005, .218, "曲线越靠近左上角，模型越能区分高客流和普通客流。", color=MUTED, fontsize=10.5)
    info.text(.005, .124, "表中两项比率按各自的预警门槛计算。", color=MUTED, fontsize=10.5)
    info.text(.005, .030, "绿点标出所选模型的门槛，灰色虚线表示随机排序。", color=MUTED, fontsize=10.5)
    return figure


def panels(title, subtitle, width=11.4, height=5.5):
    fig, axes = plt.subplots(1, 2, figsize=(width, height))
    fig.subplots_adjust(top=.76, bottom=.17, left=.14, right=.96, wspace=.32)
    fig.text(.045, .88, title, fontsize=17, weight="bold")
    fig.text(.045, .805, subtitle, color=MUTED, fontsize=10.5)
    for ax in axes:
        ax.spines[["top", "left", "right"]].set_visible(False)
        ax.grid(axis="x")
    return fig, axes


def bars(ax, labels, values, colors, unit, fmt=",.0f", limit=None):
    rects = ax.barh(labels, values, color=colors, height=.56)
    ax.invert_yaxis()
    ax.set_xlim(0, limit or max(values) * 1.24)
    ax.set_xlabel(unit)
    ax.bar_label(rects, labels=[format(v, fmt) for v in values], padding=5, fontsize=10)


def regression_comparison(metrics, period):
    rows = metrics.loc[metrics.scope == "overall"]
    fig, (left, right) = panels(f"{period}的客流预测误差",
        "按同一批记录比较四种回归方案和节前修正效果   /   数值越小，预测越接近实测")
    bars(left, REG_NAMES, rows.mae, REG_COLORS, "平均绝对误差 MAE（人次）")
    bars(right, REG_NAMES, rows.rmse, REG_COLORS, "均方根误差 RMSE（人次）")
    right.tick_params(labelleft=False)
    return fig


def diagnosis():
    train, _ = prepare_train_validation()
    sample = fitting_sample(train)
    y = pd.Series(regression.predict_from_parameters(
        sample, load_parameters(regression), corrected=False,
    ), index=sample.index)
    residual = sample.passengers - y
    grouped = residual.abs().groupby(pd.qcut(y, 5), observed=True).mean()
    subset = residual[regression.preholiday_departures(sample)]
    fig, (left, right) = panels("回归模型在哪些情况下容易低估客流？",
        f"修正前的训练残差为实测减拟合   /   节前工作日出境共 {len(subset)} 条，其中 {(subset > 0).sum()} 条低估")
    bars(left, ["低", "较低", "中", "较高", "高"], grouped, REG_COLORS,
         "按拟合客流分五组的平均绝对残差（人次）")
    right.grid(False)
    right.grid(axis="y")
    right.scatter(np.arange(len(subset)), subset / 10000, s=25,
                  color=np.where(subset > 0, GOLD, BLUE), alpha=.83)
    right.axhline(0, color=MUTED, lw=1)
    right.axhline(subset.mean()/10000, color=TEAL, ls="--",
                  label=f"平均残差  {subset.mean():,.0f} 人次")
    right.legend(frameon=False, loc="upper left", fontsize=10)
    right.margins(y=.24)
    right.set(xlabel="节前出境记录（按日期和口岸排列）", ylabel="残差（万人次）")
    return fig


def classification_comparison(metrics):
    rows = metrics.loc[metrics.scope == "全部记录"].set_index("scheme").loc[list(SCHEMES)]
    fig, (left, right) = panels("测试期的预警表现",
        "四种方案分别沿用各自在验证期选取的门槛   /   F2 对召回率赋予较高权重")
    bars(left, NAMES, rows.f2, COLORS, "F2 分数", ".4f", 1.13)
    y = np.arange(4)
    for sign, field, color, name in ((-1, "fp", BLUE, "误报"), (1, "fn", GOLD, "漏报")):
        rects = right.barh(y + .16 * sign, rows[field], height=.28, color=color, label=name)
        right.bar_label(rects, padding=4, fontsize=10)
    right.set(yticks=[], xlim=(0, rows.fp.max()*1.2), xlabel="记录数（条）")
    right.invert_yaxis()
    right.legend(frameon=False, loc="upper right", bbox_to_anchor=(1.03, 1.18), ncol=2)
    return fig


def scenarios(metrics, classification):
    labels = ["普通工作日", "普通周末", "两地至少一地放假", "内地补班", f"显著降雨预报{HIGH_PSR_LABEL}"]
    scopes = labels if classification else ["ordinary_weekday", "ordinary_weekend",
                                          "either_holiday", "mainland_makeup_workday",
                                          HIGH_PSR_SCOPE]
    points = metrics.loc[metrics.scope.isin(scopes)]
    names = NAMES if classification else REG_NAMES
    colors = COLORS if classification else REG_COLORS
    field = "precision" if classification else "mae"
    title = "不同日期的预警精确率" if classification else "不同日期的平均绝对误差"
    fig, ax = plt.subplots(figsize=(11.3, 5.65))
    fig.subplots_adjust(top=.70, left=.19, bottom=.16, right=.94)
    fig.text(.05, .88, title, weight="bold", fontsize=17)
    fig.text(.05, .803, "测试期   /   日期分组允许重叠   /   内地补班样本较少", color=MUTED)
    y = np.arange(len(labels))
    for i, (name, color) in enumerate(zip(names, colors)):
        x = [points.loc[points.scope == key, field].iloc[i] for key in scopes]
        ax.scatter(x, y + .115 * (i - (len(names)-1)/2), color=color, marker="os^D*"[i],
                   s=55, label=name)
    ax.set_yticks(y, ["普通工作日", "普通周末", "至少一地放假", "内地补班", f"预报{HIGH_PSR_LABEL}"])
    ax.set_xlabel("精确率（命中数占预警数的比例）" if classification else "MAE（人次）")
    if classification:
        ax.set_xlim(-.02, 1.02)
        ax.xaxis.set_major_formatter(PercentFormatter(1))
    else:
        ax.set_xlim(left=0)
    ax.invert_yaxis()
    ax.grid(axis="x")
    ax.legend(loc="lower center", bbox_to_anchor=(.49, 1), frameon=False, ncol=len(names),
              fontsize=10, columnspacing=1.2, handletextpad=.25)
    return fig


def monthly():
    rows = pd.read_csv(EVAL / "分月表现.csv")
    fig, (left, right) = panels("分月检查客流低估与预警漏报",
        "测试期   /   各月的记录数略有差异   /   低估指预测低于实测，漏报指达到人数线却未预警")
    colors = [GOLD if m.endswith("-08") else BLUE for m in rows.month]
    bars(left, rows.month, rows.under / rows.n_rows, colors, "低估记录占比", ".1%", 1.23)
    left.set_xticks([0, .25, .5, .75, 1])
    left.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    bars(right, rows.month, rows.fn, colors, "漏报记录数（条）")
    return fig


def main():
    reg = pd.read_csv(EVAL / "回归测试指标.csv")
    cls = pd.read_csv(EVAL / "分类测试指标.csv")
    save_png(regression_comparison(pd.read_csv(REG / "回归验证指标.csv"), "验证期"), "07_回归验证误差.png")
    save_png(diagnosis(), "08_回归残差与节前出境.png")
    save_png(network_figure(load(CLS_MODELS, "贝叶斯网络.json")["parameters"]["parents"]), "09_贝叶斯网络.png")
    save_png(build_figure(*validation_predictions()), "10_验证期ROC曲线.png")
    save_png(regression_comparison(reg, "测试期"), "11_回归测试误差.png")
    save_png(scenarios(reg, False), "12_分场景回归误差.png")
    save_png(classification_comparison(cls), "13_分类测试表现.png")
    save_png(scenarios(cls, True), "14_分场景预警精确率.png")
    save_png(monthly(), "15_分月低估与漏报.png")
