# 香港主要陆路口岸次日客流预测与高客流预警

解压后保持 `code/` 与 `data/` 并列。在同时能看到这两个目录的位置执行下方命令。

## 运行原型

使用 Node.js 20 或更高版本，在 Windows 上双击 [启动原型.cmd](原型/启动原型.cmd)，或在终端执行 `node "code/原型/server.mjs"`。保持终端开启，在浏览器打开 [本地回放](http://127.0.0.1:8787/)。历史回放和模型对照只需 Node.js，运行情景预测还需安装 Python 依赖。

[原型操作与测试](原型/README.md) · [数据来源](../data/README.md) · [逐日结果](../data/results/模型评估/测试期逐日结果.csv) · [项目仓库](https://github.com/lzndXJ/Statistical_Analysis_and_Modeling_Final_Project)

## 分析程序与复现方法

验证环境为 Windows、Python 3.13.9，直接依赖版本见 [requirements.txt](requirements.txt)。图形使用 Matplotlib 的非交互后端，系统需有微软雅黑、Noto Sans CJK SC 或黑体等中文字体。

## 完整复现

```powershell
python -m pip install -r code/requirements.txt
python -X utf8 code/main.py all
python -B -X utf8 -m unittest discover -s code/tests
```

`all` 先核验客流快照、日历和合表，再生成分析表格、拟合模型、评估并出图。使用 [data/processed/](../data/processed/) 中已有的四份 CSV 和选定的分类配置，执行过程中无需下载数据。会更新 `data/results/`、`data/models/` 和 `figures/` 内的同名输出，保留输入数据。不同数值库可能引入极小的浮点差异。

## 分步运行

通过 `python -X utf8 code/main.py 命令名` 运行下列步骤。[main.py](main.py) 统一设置模块路径和数值计算线程数。

| 命令名 | 执行内容 | 主要输出 |
|---|---|---|
| `check` | 从官方快照核验清洗结果，根据公告重建并核对日历，重新计算合表 | 仅读取并核对 [data](../data/README.md) |
| `eda` | 描述统计、分方向相关分析、双因素及降雨分档方差分析 | [探索分析](../data/results/探索分析/) |
| `train` | 拟合四种回归和四种分类模型，完成回归诊断、AIC 搜索及验证门槛选择 | [回归模型](../data/results/回归模型/)、[分类模型](../data/results/分类模型/)及[模型参数](../data/models/) |
| `evaluate` | 加载八个模型的参数，核对时间边界，比较预警规则、回归方案和节前修正效果 | [预警规则对照](../data/results/分类模型/预警规则验证对照.csv)及[模型评估](../data/results/模型评估/) |
| `figures` | 从输入、已保存的参数和评估表绘图 | `figures/` 下的报告图 1 至 15（运行时生成） |
| `directions` | 从逐日表生成六个方向的客流和预警回放图 | 本地 `tmp/分方向回放/` |
| `search` | 重现扩展预警方案的配置筛选及缩短验证期后的比较 | 在终端显示最优配置、门槛与 F₂，不改写模型 |

`check`、`eda`、`train`、`evaluate` 和 `figures` 按顺序组成 `all`。`search` 与 `directions` 可单独运行。测试读取已生成的模型和逐日结果。

## 公共模块

[公共模块](公共模块/)供数据准备、探索分析、两类模型、评估和绘图共用。

| 文件 | 职责 |
|---|---|
| [项目配置.py](公共模块/项目配置.py) | 研究区间与样本划分、香港时间的预报截止时刻、口岸和方向顺序、日历字段、降雨等级、高客流分位数及评价场景名称 |
| [文件读写.py](公共模块/文件读写.py) | 定位项目根目录，管理数据、模型、结果与图表路径，核对输入文件版本，读写 CSV 和 JSON |
| [数据与特征.py](公共模块/数据与特征.py) | 按自然日匹配历史客流，构造星期和预报变量，划分样本，计算人数线和高客流标签，生成各场景的分组条件 |

`TRAIN_END` 和 `VALIDATION_END` 分别为训练期和验证期的最后一天。验证期和测试期均从前一区间结束后的次日开始。边界复核在验证期首尾各去掉一天，日历延伸到研究结束日的次日，供节前判断使用。

`HIGH_TRAFFIC_PERCENTILE` 取 80。各方向人数线由 `passenger_thresholds` 依据训练期保留的 3,641 条记录计算。`fitting_sample` 再按历史窗口和预报的完整性确定 3,587 条拟合记录。`PSR_NAMES` 按由低到高的顺序列出五档预报，`BINARY_PSR_STARTS` 中的首个等级“中高”是正式二档方案的分界。

[回归公共模块](回归建模/回归公共模块.py)负责回归方程的设计矩阵、最小二乘估计、预测和误差计算。[分类公共模块](分类建模/分类公共模块.py)负责相邻假期特征、相对客流和训练权重。

## 模型参数与使用方法

每种方案的 JSON 均包含方案名称 `scheme`、训练截止日期 `training_end`、共同拟合样本数 `fitting_rows`、输入文件校验值 `input_sha256` 和预测参数 `parameters`。评估时按方案读取参数，并核对方案名称与输入版本。

| [回归模型参数](../data/models/回归模型/) | [分类模型参数](../data/models/分类模型/) |
|---|---|
| [历史客流回归](../data/models/回归模型/历史客流回归.json) | [朴素贝叶斯](../data/models/分类模型/朴素贝叶斯.json) |
| [节假日回归](../data/models/回归模型/节假日回归.json) | [逻辑回归](../data/models/分类模型/逻辑回归.json) |
| [降雨预报回归](../data/models/回归模型/降雨预报回归.json) | [贝叶斯网络](../data/models/分类模型/贝叶斯网络.json) |
| [星期交互降雨回归](../data/models/回归模型/星期交互降雨回归.json) | [误差分布概率模型](../data/models/分类模型/误差分布概率模型.json) |

回归模型的 `coefficients` 按各自程序的设计矩阵列顺序保存。两种使用预报的回归模型均另存 `fallback` 系数，用于缺少降雨预报的记录。星期交互降雨回归还保存节前修正量 `correction` 和对应样本数 `correction_count`。修正前后的估计共用同一文件，调用 `predict_from_parameters` 时设置 `corrected=False` 可复现修正前的结果。

例如，在项目根目录运行下列 Python 代码，可直接用节假日回归的已保存参数预测测试期客流。

```python
import sys
sys.path.insert(0, "code")
from main import configure_paths

configure_paths()
import 节假日回归
from 公共模块.数据与特征 import prepare_train_test
from 回归模型对照 import load_parameters

_, test = prepare_train_test()
inputs = test.drop(columns="passengers")
params = load_parameters(节假日回归)
predicted = 节假日回归.predict_from_parameters(inputs, params)
print(predicted[:6])
```

## 分析与模型

- [数据准备](数据准备/)负责客流清洗、日历、天气和合表。重新计算天气表时，可另备[来源清单](../data/audit/weather_sources.json)所列文件，以清单中的文件名放入 `tmp/weather-source/`，再执行 `python -X utf8 code/数据准备/build_weather.py --output-dir tmp/weather-check`。此命令将天气表写入 `tmp/weather-check/processed/weather_daily.csv`，来源清单写入 `tmp/weather-check/audit/weather_sources.json`。省略 `--output-dir` 时，默认输出到 `data/processed/` 和 `data/audit/`。也可用 `--source-dir` 指定已有的原始资料目录。指定 `--download` 可请求缺少的公开源文件，外部来源更新可能使重建结果与历史快照不同。
- [探索分析](探索分析/)按完整观测、训练拟合样本和验证记录分别计算。相关系数表的 `psr_spearman` 为五档预报秩相关，`lag_7_weekday_adjusted` 为两列分别减去各自星期均值后的相关。降雨分档表的切点按五档从低到高编号，例 `3` 表示在第三档之后分组，`1234` 表示保留五档。
- [回归建模](回归建模/)在共同样本上拟合四种回归。AIC 搜索遍历 896 种设计，保留 11 种验证结果。三档 A 的切点为 2 和 3，三档 B 为 3 和 4。系数与联合检验针对节前修正前的星期交互降雨回归。所有回归模型均保存历史客流的训练均值、标准差和回归系数。
- [分类建模](分类建模/)生成六个人数阈值和四个分类参数文件。参数中的 `passenger_thresholds` 按方向确定，`alert_threshold` 在验证期按方案确定。预警配置筛选同时考虑相对客流特征、交互、训练权重、岭惩罚、误差分组与分布及附加贝叶斯分量。优先比较全验证期 F₂，再比较用 2026-03-01 前的验证记录定门槛后在余下验证记录上的 F₂，最后优先误报少的配置。
- [模型评估](模型评估/)以日期、口岸、方向对齐预测。`scope` 为总体、口岸方向或场景。假期、周末和天气分组可能重叠，分组数量不可直接相加。`分月表现.csv` 的 `mean_error` 采用预计减实测，负值表示总体偏低。`under` 统计低估条数。
- [绘图](绘图/)按报告顺序输出 PNG。[自动测试](tests/)覆盖数据质量、历史窗口、人数线和预警门槛、验证期边界、场景分组、节前修正、隐藏目标实测值后的预测一致性以及逐日结果复算。

## 结果核对

[测试期逐日结果](../data/results/模型评估/测试期逐日结果.csv)应为 918 行、10 列。使用未取整人次计算 MAE 为 9,971.78，RMSE 为 12,954.22。353 条实际高客流中命中 340 条，漏报 13 条。另有 111 条误报、454 条正确未预警。字段与回放示例见[数据接口](原型/README.md#数据接口与判定)。
