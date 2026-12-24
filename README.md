# 香港主要陆路口岸次日客流预测与高客流预警

模拟在香港时间前一天 18:00，为罗湖、落马洲支线和深圳湾的入境及出境方向估计次日通关人次，并提示达到历史高客流水平的风险。

**[项目报告 PDF](deliverables/项目报告.pdf)**　·　[报告源文件](deliverables/香港主要陆路口岸次日客流预测与高客流预警.md)　·　[运行预测与预警原型](code/原型/README.md)　·　[查看逐日结果](data/results/模型评估/测试期逐日结果.csv)　·　[复现分析](code/README.md)

## 主要发现

2026 年 6 月至 10 月共 153 天，每日六条记录。采用星期交互降雨回归并修正节前工作日的出境预测，测试期 MAE 为 **9,972 人次**。误差分布概率模型识别出 **340 / 353** 条高客流，漏报 13 条，误报 111 条。

预警依据是各方向训练期第 80 百分位人数线。普通周末和假期六个方向全部预警，仍需结合预计人次和风险水平判断关注次序。以上为固定历史区间的回测结果。

## 项目内容

| 目录 | 内容 |
|---|---|
| [data](data/README.md) | 官方快照、数据生成过程、字段解释及核验记录 |
| [code](code/README.md) | [公共模块](code/公共模块/)、数据准备、统计分析、建模、评估、绘图和测试 |
| [data/processed](data/processed/) | [完整客流](data/processed/passenger_daily.csv)、[日历](data/processed/holidays.csv)、[天气](data/processed/weather_daily.csv)和[合并分析表](data/processed/traffic_calendar.csv) |
| [data/models](data/models/) | [四种回归模型参数](data/models/回归模型/)和[四种分类模型参数](data/models/分类模型/)，每种方案一个 JSON 文件 |
| [data/results](data/results/) | [探索分析](data/results/探索分析/)、[回归模型](data/results/回归模型/)、[分类模型](data/results/分类模型/)及[模型评估](data/results/模型评估/) |
| [figures](figures/) | 按报告顺序编号的 15 张分析图及 5 张[原型截图](figures/原型截图/) |
| [deliverables](deliverables/README.md) | 课程报告和提交材料说明 |
| [docs](docs/) | [分工与协作](docs/分工与协作.md)及[原型交接与验收说明](docs/原型交接说明.md) |

逐日结果采用[星期交互降雨回归](data/models/回归模型/星期交互降雨回归.json)和[误差分布概率模型](data/models/分类模型/误差分布概率模型.json)。八种方案均可直接加载已保存的参数，运行 `python -X utf8 code/main.py evaluate` 即可重新评估。

提交包中保留并列的 `code/` 和 `data/` 两个目录。程序入口和依赖清单在 `code/`，四份输入表、模型参数和评估表分别在 `data/processed/`、`data/models/` 和 `data/results/`。仓库内的 `figures/`、`docs/` 和 `deliverables/` 用于浏览报告和协作记录。

## 运行原型

在项目根目录使用 Node.js 20 及以上版本执行 `node "code/原型/server.mjs"`，保持终端运行，打开[本地历史回放](http://127.0.0.1:8787/)。默认展示 2026 年 6 月 18 日的六个方向，点击「事后核对实测客流」再查看实测和预警判定。回放与模型对照可离线使用。修改输入运行模型还需安装下方的 Python 依赖。

[启动、录屏和验收](code/原型/README.md)　·　[报告与答辩截图](figures/原型截图/)

## 复现分析

使用 Python 3.13，在仓库根目录执行以下命令。依赖安装后，完整分析使用随项目提供的本地数据。

```powershell
python -m pip install -r code/requirements.txt
python -X utf8 code/main.py all
python -B -X utf8 -m unittest discover -s code/tests
```

[程序说明](code/README.md)列出分步命令、参数文件和验证方法。只需阅读报告或查看结果时，可直接打开相应文件。
