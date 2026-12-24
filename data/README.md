# 香港主要陆路口岸客流数据、模型参数与分析结果

查看某天的预测与预警，请打开[测试期逐日结果](results/模型评估/测试期逐日结果.csv)，按日期、口岸和方向筛选。比较模型表现，请查看[回归测试指标](results/模型评估/回归测试指标.csv)和[分类测试指标](results/模型评估/分类测试指标.csv)。

## 目录说明

`data/` 与 `code/` 并列。下表路径相对于本文件所在的 `data/` 目录。

| 位置 | 内容 | 用途 |
|---|---|---|
| [raw/](raw/) | 原始客流压缩快照及下载记录 | 追溯来源，核对清洗后的客流 |
| [audit/](audit/) | 客流核验、发布时间抽查、天气来源清单、合表核验 | 查询数据版本、预报缺失及特殊天气筛选明细 |
| [processed/](processed/) | 完整客流、日历、天气和合并分析表，共 4 份 CSV | 构造历史特征、划分样本、训练模型与模拟预测 |
| [models/](models/) | 4 份回归参数和 4 份分类参数，均为 JSON | 加载已训练的模型，复算指标或运行情景预测 |
| [results/](results/) | 18 份 CSV，按分析阶段分为 4 组 | 查阅统计检验、模型比较和逐日预测，供原型回放与绘图 |

## 四份 CSV 如何生成

三份逐日表各有独立来源。`raw/` 只保存香港入境事务处的客流快照和下载记录。日历来自两地假期公告，天气来自香港天文台归档。三份表按目标日期合并后，生成第四份表 `traffic_calendar.csv`。

```text
原始客流快照 → passenger_daily.csv ─┐
两地假期公告 → holidays.csv ────────┼→ 按日期合并并筛选 → traffic_calendar.csv
天气历史归档 → weather_daily.csv ───┘
```

1. **客流**　[客流清洗程序](../code/数据准备/clean_passenger.py)核对[下载记录](raw/passenger_source.json)，从[原始快照](raw/statistics_on_daily_passenger_traffic.csv.gz)的 63,678 条记录中筛选研究日期和三个口岸，保留每天六个方向的客流。
2. **日历**　[日历生成程序](../code/数据准备/build_holidays.py)根据第 2 节所列公告中的放假和调休日期，逐日标记两地假期、补班与周末。日历多保留一天，供最后一个预测日判断次日是否放假。
3. **天气**　[天气处理程序](../code/数据准备/build_weather.py)读取[来源清单](audit/weather_sources.json)中的预报归档、警告记录和气象观测，按预测截止时刻筛选预报。原始天气归档另行保存，日常复现直接读取已生成的天气表。
4. **合并与筛选**　[合表程序](../code/数据准备/merge_traffic_calendar.py)以客流表为基础，按日期匹配日历和天气。同一天的六个方向共用同一份日历和降雨预报。合并后仍有 6,210 条记录，再按第 4 节的规则排除 28 条，得到 6,182 条建模记录。

**为什么还要保留完整客流表？** 合表决定哪些记录参与拟合和评价。对目标日 D，程序从完整客流表提取 D−2 和 D−7 的客流，并计算 D−8 至 D−2 的七天均值。这样即使合表排除了某天的记录，历史窗口也不会错位。

### 文件与数据范围

客流观测覆盖 2024-01-01 至 2026-10-31。以 `date`、`control_point` 和 `direction` 唯一标识一条记录。日期、发布时间和模拟预测时点均采用香港时间，客流单位为人次。

| 文件 | 范围与粒度 | 用途 |
|---|---|---|
| [processed/passenger_daily.csv](processed/passenger_daily.csv) | 1,035 天，6,210 条 | 完整客流，生成历史特征与全期描述统计 |
| [processed/holidays.csv](processed/holidays.csv) | 1,036 天，每日一条 | 当日及相邻日的日历信息，延伸至 2026-11-01 |
| [processed/weather_daily.csv](processed/weather_daily.csv) | 1,035 天，每日一条 | 保存预报等级、发布时间、归档时间及用于核验的气象记录 |
| [processed/traffic_calendar.csv](processed/traffic_calendar.csv) | 1,032 个有记录的日期，6,182 条，17 列 | 训练、验证和测试使用的分析表 |

## 1. 客流统计

数据来自香港特别行政区政府入境事务处，经 DATA.GOV.HK 提供。[官方英文 CSV](https://www.immd.gov.hk/opendata/eng/transport/immigration_clearance/statistics_on_daily_passenger_traffic.csv) · [字段说明](https://www.immd.gov.hk/opendata/eng/transport/immigration_clearance/data_specification_for_statistics_on_daily_passenger_traffic.pdf) · [使用条款](https://data.gov.hk/en/terms-and-conditions)

2026-11-23 下载的[原始压缩快照](raw/statistics_on_daily_passenger_traffic.csv.gz)覆盖 2021-01-01 至 2026-11-22。[来源记录](raw/passenger_source.json)载有下载时间、链接和校验值。清洗时筛选日期与口岸，统一日期和方向编码并排序。

| 字段 | 含义 |
|---|---|
| `date` | 目标日，格式为 YYYY-MM-DD |
| `control_point` | Lo Wu 为罗湖，Lok Ma Chau Spur Line 为落马洲支线，Shenzhen Bay 为深圳湾。落马洲支线与 Lok Ma Chau 分开统计 |
| `direction` | arrival 为入境香港，departure 为出境香港 |
| `hong_kong_residents`、`mainland_visitors`、`other_visitors` | 香港居民、内地访客和其他访客人次 |
| `passengers` | 三类旅客合计，取官方 Total 字段 |

清洗结果中六个方向各有 1,035 条记录，无重复主键或缺失日期。四个人次字段均为非负整数，分项合计逐行与总量相符。完整客流表未作插补、截尾或异常值替换。详见[客流核验结果](audit/passenger_audit.json)。

[发布时间抽查](audit/passenger_release_evidence.json)覆盖 2026-10-01 至 10-04。四个上午归档的快照均含上一日的六条客流。回测在目标日 D 的前一天 18:00 使用 D−2 及更早的客流。抽查只覆盖上述四天，实际应用须再检查数据发布状态。

## 2. 假期与补班

- 香港公众假期及补假。 [2024 年公告](https://www.info.gov.hk/gia/general/202305/25/P2023052500209.htm) · [2025 年公告](https://www.info.gov.hk/gia/general/202405/03/P2024043000414.htm) · [2026 年公告](https://www.info.gov.hk/gia/general/202505/16/P2025051300354.htm)
- 内地放假与调休补班。 [2024 年国务院办公厅通知](https://app.www.gov.cn/govdata/gov/202310/25/508678/article.html) · [2025 年国务院公报，第 23 页](https://www.gov.cn/gongbao/2024/issue_11726/material/gwygb202433.pdf#page=23) · [2026 年国务院公报，第 17–18 页](https://www.gov.cn/gongbao/2025/issue_12406/material/gwygb202532.pdf#page=17)

| 字段 | 赋值规则 |
|---|---|
| `hk_holiday` | 香港公告列明的公众假期或补假记为 1。通用星期日由周末标记表示 |
| `mainland_holiday` | 内地公告所列放假区间记为 1，含区间内周末 |
| `mainland_makeup_workday` | 内地明确指定的调休补班日记为 1 |
| `is_weekend` | 星期六、星期日记为 1，补班日也保留自然星期属性 |
| `hk_holiday_name`、`mainland_holiday_name`、`mainland_makeup_workday_for` | 日期对应的香港假期、内地假期及补班对应假期名称 |
| `hk_source_url`、`mainland_source_url` | 相应公告链接 |

两地可在同一天放假。普通工作日和普通周末均排除两地放假及内地补班日期。日历按日期作多对一连接，原客流主键和人次不变。2026-11-01 仅供相邻假期查询。

## 3. 显著降雨概率

香港天文台的[九天天气预报归档](https://data.gov.hk/en-data/dataset/hk-hko-rss-9-day-weather-forecast/resource/655202ef-aef7-4ad6-8c1b-f75878cd3ebe)提供次日显著降雨概率。[显著降雨](https://www.hko.gov.hk/en/education/weather/rain/00568-Q-%26-A-for-Probability-of-Significant-Rain.html)指全港普遍日雨量达到 10 毫米或以上。模型使用概率等级，不能据此得到次日降雨毫米数。

- 对目标日 D，从 D−1 当日截至 18:00 已发布且已归档的版本中取最新可用预报。`forecast_published_at_hkt` 和 `forecast_archived_at_hkt` 分别记录发布时间与归档时间。归档间隔可能导致所选版本早于实时最新预报。
- 分析表只引入 `forecast_psr`。Low、Medium Low、Medium、Medium High、High 依次表示低、中低、中等、中高、高。基本回归将最后两档合并为一组，前三档为另一组。贝叶斯网络学习结构时保留五档。
- 完整天气表有 1,034 天具备符合条件的预报。2024-12-20 的前一天只有 21:20 的归档，六条预报留空。筛选后的分析表有 1,031 天、6,176 条记录具备预报。
- 天气表中的实测雨量、气温、当日警告及其余天气字段均不作为预测变量。当天热带气旋信号用于核对特殊天气记录。原始文件链接和校验值见[天气来源清单](audit/weather_sources.json)。

## 4. 特殊天气与样本划分

仅对截至 2026-05-31 的记录核对台风影响。先按口岸、方向和是否周末分组，以训练期未达八号信号且两地均无放假、内地无补班的日期估计各组正常范围。仅当当日八号或以上热带气旋警告生效，且实测人次低于本组 $Q_1-1.5(Q_3-Q_1)$ 时，才从拟合与验证用的分析表排除该条记录。单独出现偏高或偏低的人次均不触发删除。

训练期排除 13 条，验证期排除 15 条。2025-07-20、2025-09-23 和 2025-09-24 三天的六个方向均符合排除条件。测试期保留全部记录。具体日期、方向、客流和分组下限列于[合表核验记录](audit/traffic_calendar_audit.json)的 `screening.excluded`。

| 区间 | 目标日期（含首尾） | 原始记录 | 排除 | 保留 | 用于拟合或评价 |
|---|---|---:|---:|---:|---:|
| 训练 | 2024-01-01 至 2025-08-31 | 3,654 | 13 | 3,641 | 3,587 |
| 验证 | 2025-09-01 至 2026-05-31 | 1,638 | 15 | 1,623 | 1,623 |
| 测试 | 2026-06-01 至 2026-10-31 | 918 | 0 | 918 | 918 |

训练期保留记录全部用于计算各方向 P80。拟合时另扣除最初八天缺少完整历史的 48 条和缺预报的 6 条。历史窗口始终从完整客流表按自然日匹配。

研究日期、口岸方向及预报等级见[项目配置](../code/公共模块/项目配置.py)。[数据与特征](../code/公共模块/数据与特征.py)给出历史窗口、人数线和样本划分的计算方法。数据检查命令见[程序说明](../code/README.md)。

## 5. 模型参数

每个 JSON 对应一种方案。下表最后一行是逐日结果和原型情景预测使用的两种模型。回归模型估计次日人次，分类模型估计实际客流达到该方向人数线的概率。

| [回归模型](models/回归模型/) | [分类模型](models/分类模型/) |
|---|---|
| [历史客流回归](models/回归模型/历史客流回归.json) | [朴素贝叶斯](models/分类模型/朴素贝叶斯.json) |
| [节假日回归](models/回归模型/节假日回归.json) | [逻辑回归](models/分类模型/逻辑回归.json) |
| [降雨预报回归](models/回归模型/降雨预报回归.json) | [贝叶斯网络](models/分类模型/贝叶斯网络.json) |
| [星期交互降雨回归](models/回归模型/星期交互降雨回归.json) | [误差分布概率模型](models/分类模型/误差分布概率模型.json) |

各文件用 `scheme` 标明方案，`training_end` 和 `fitting_rows` 记录训练截止日期与拟合样本数，`parameters` 保存预测参数。`input_sha256` 记录合表、完整客流表和日历表的校验值，供程序核对输入版本。

回归指标中，星期交互降雨回归分别报告节前出境修正前、修正后的结果。两行共用一份参数文件，因此 4 个回归模型有 5 行总体指标。

## 6. 分析结果

| 目录 | 表格及用途 |
|---|---|
| [探索分析](results/探索分析/)（6 份） | [分方向描述统计](results/探索分析/分方向描述统计.csv)、[各方向星期均值](results/探索分析/各方向星期均值.csv)和[日期类别客流统计](results/探索分析/日期类别客流统计.csv)描述客流分布。[分方向相关系数](results/探索分析/分方向相关系数.csv)、[双因素方差分析](results/探索分析/双因素方差分析.csv)和[降雨分档比较](results/探索分析/降雨分档比较.csv)用于分析变量关系与分组差异。 |
| [回归模型](results/回归模型/)（5 份） | [模型选择比较](results/回归模型/模型选择比较.csv)与[回归验证指标](results/回归模型/回归验证指标.csv)用于选型。[回归系数与显著性](results/回归模型/回归系数与显著性.csv)、[回归联合检验](results/回归模型/回归联合检验.csv)和[多重共线性检查](results/回归模型/多重共线性检查.csv)用于解释和诊断模型。 |
| [分类模型](results/分类模型/)（3 份） | [高客流人数阈值](results/分类模型/高客流人数阈值.csv)列出六个方向的人数线。[分类验证指标](results/分类模型/分类验证指标.csv)列出各方案的概率门槛和表现，[预警规则验证对照](results/分类模型/预警规则验证对照.csv)比较三种预警规则。 |
| [模型评估](results/模型评估/)（4 份） | [回归测试指标](results/模型评估/回归测试指标.csv)和[分类测试指标](results/模型评估/分类测试指标.csv)用于比较不同方案。[测试期逐日结果](results/模型评估/测试期逐日结果.csv)和[分月表现](results/模型评估/分月表现.csv)分别给出最终方案的逐条记录和月度汇总。 |

查看测试期总体表现时，回归表筛选 `scope=overall`，分类表筛选 `scope=全部记录`。周末、假期、天气等场景可能重叠，各场景的记录数不能直接相加。

### 如何核对一条预警

[测试期逐日结果](results/模型评估/测试期逐日结果.csv)包含 153 天 × 6 个口岸方向，共 918 条记录、10 列。

| 字段 | 含义 |
|---|---|
| `date`、`control_point`、`direction` | 目标日期、口岸、方向，三者共同定位一条记录 |
| `actual_passengers`、`predicted_passengers` | 实测人次和预计人次。复算误差时使用未取整的预测值 |
| `min_high_passengers`、`actual_high` | 该方向的高客流人数线。实测人次达到或超过人数线时，`actual_high` 为 `True` |
| `probability`、`alert_threshold`、`alert` | 达线概率、验证期选定的概率门槛、是否预警。概率达到或超过门槛时，`alert` 为 `True` |

例如，2026-06-18 罗湖出境预计约 96,975 人次，低于 104,626 人次的人数线。达线概率为 33.88%，超过约 8.85% 的预警门槛，因此系统发出预警。当日实测 126,942 人次，核对结果为命中。

## 7. 使用与复现

- **原型回放**使用逐日结果、评估指标、人数线和日历天气数据。缺少静态图时，原型直接用本地 CSV 绘图。运行方法见[原型说明](../code/原型/README.md)。
- **核验数据**时，在 `code/` 和 `data/` 所在的项目根目录执行 `python -X utf8 code/main.py check`。程序从快照复核客流、按公告日期重建日历，并使用已有天气表复算合表。核验过程不改写文件。
- **重新生成模型与结果**时，按[程序说明](../code/README.md)安装依赖，再执行 `python -X utf8 code/main.py all`。该命令使用 `data/processed/` 中的四份 CSV，更新 `data/models/`、`data/results/` 和项目根目录 `figures/` 下的同名输出。
- **从原始资料重建四份 CSV**时，先按[天气来源清单](audit/weather_sources.json)中的文件名准备好 `tmp/weather-source/`，再在项目根目录依次执行以下命令。命令会写入 `data/processed/` 并更新对应的 `data/audit/` 记录。若只需复现分析，可跳过这一步。

```powershell
python -X utf8 code/数据准备/clean_passenger.py
python -X utf8 code/数据准备/build_holidays.py
python -X utf8 code/数据准备/build_weather.py
python -X utf8 code/数据准备/merge_traffic_calendar.py
```
