# 香港主要陆路口岸次日客流预测与高客流预警

模拟在香港时间前一天 18:00，为罗湖、落马洲支线和深圳湾的入境及出境方向估计次日通关人次，并提示达到历史高客流水平的风险。

**[阅读课程报告](deliverables/香港主要陆路口岸次日客流预测与高客流预警.md)**　·　[查看逐日结果](results/模型评估/测试期逐日结果.csv)　·　[复现分析](code/README.md)

## 主要发现

2026 年 6 月至 10 月共 153 天，每日六条记录。采用星期交互降雨回归并修正节前工作日的出境预测，测试期 MAE 为 **9,972 人次**。误差分布概率模型识别出 **340 / 353** 条高客流，漏报 13 条，误报 111 条。

预警依据是各方向训练期第 80 百分位人数线。普通周末和假期六个方向全部预警，仍需结合预计人次和风险水平判断关注次序。以上为固定历史区间的回测结果。

## 项目内容

| 目录 | 内容 |
|---|---|
| [data](data/README.md) | 官方快照、逐日数据、字段解释及核验记录 |
| [code](code/README.md) | [公共模块](code/公共模块/)、数据准备、统计分析、建模、评估、绘图和测试 |
| [models](models/) | [四种回归模型参数](models/回归模型/)和[四种分类模型参数](models/分类模型/)，每种方案一个 JSON 文件 |
| [results](results/) | [探索分析](results/探索分析/)、[回归模型](results/回归模型/)、[分类模型](results/分类模型/)及[模型评估](results/模型评估/) |
| [figures](figures/) | 依课程报告出现顺序编号的 15 张图 |
| [deliverables](deliverables/README.md) | 课程报告和提交材料说明 |
| [docs](docs/) | [分工与协作](docs/分工与协作.md)及[原型交接与验收说明](docs/原型交接说明.md) |

逐日结果采用[星期交互降雨回归](models/回归模型/星期交互降雨回归.json)和[误差分布概率模型](models/分类模型/误差分布概率模型.json)。八种方案均可直接加载已保存的参数，运行 `python -X utf8 code/main.py evaluate` 即可重新评估。

## 运行

使用 Python 3.13，在仓库根目录执行以下命令。依赖安装后，完整分析使用随项目提供的本地数据。

```powershell
python -m pip install -r requirements.txt
python -X utf8 code/main.py all
python -B -X utf8 -m unittest discover -s code/tests
```

[程序说明](code/README.md)列出分步命令、参数文件和验证方法。只需阅读报告或查看结果时，可直接打开相应文件。
