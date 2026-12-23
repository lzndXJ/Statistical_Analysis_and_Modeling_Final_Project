# 数据来源、字段与质量核验

## 数据范围

客流观测覆盖 2024-01-01 至 2026-10-31。以 `date`、`control_point` 和 `direction` 唯一标识一条记录。日期、发布时间和模拟预测时点均采用香港时间，客流单位为人次。

| 文件 | 范围与粒度 | 用途 |
|---|---|---|
| [passenger_daily.csv](passenger_daily.csv) | 1,035 天，6,210 条 | 完整客流，生成历史特征与全期描述统计 |
| [holidays.csv](holidays.csv) | 1,036 天，每日一条 | 当日及相邻日的日历信息，延伸至 2026-11-01 以判断最后一个目标日是否在假期前 |
| [weather_daily.csv](weather_daily.csv) | 1,035 天，每日一条 | 保存预报等级、发布时间、归档时间及用于核验的气象记录 |
| [traffic_calendar.csv](traffic_calendar.csv) | 1,032 个有记录的日期，6,182 条，17 列 | 训练、验证和测试使用的分析表 |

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

| 区间 | 原始记录 | 排除 | 保留 | 用于拟合或评价 |
|---|---:|---:|---:|---:|
| 训练 | 3,654 | 13 | 3,641 | 3,587 |
| 验证 | 1,638 | 15 | 1,623 | 1,623 |
| 测试 | 918 | 0 | 918 | 918 |

训练期保留记录全部用于计算各方向 P80。拟合时另扣除最初八天缺少完整历史的 48 条和缺预报的 6 条。历史窗口始终从完整客流表按自然日匹配。

研究日期、口岸方向及预报等级见[项目配置](../code/公共模块/项目配置.py)。[数据与特征](../code/公共模块/数据与特征.py)给出历史窗口、人数线和样本划分的计算方法。数据检查命令见[程序说明](../code/README.md)。
