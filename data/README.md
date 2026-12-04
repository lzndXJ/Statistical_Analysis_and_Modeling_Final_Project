# 数据来源与验收

## 客流数据

香港特别行政区政府入境事务处提供逐日统计。项目使用 2024-01-01 至 2026-10-31 的罗湖、落马洲支线和深圳湾记录，每个口岸每天区分入境和出境。数据来源及权利归属为香港特别行政区政府入境事务处，数据经 DATA.GOV.HK 提供。提交数据时一并记录原始链接、下载日期和使用区间。 [官方英文逐日客流 CSV](https://www.immd.gov.hk/opendata/eng/transport/immigration_clearance/statistics_on_daily_passenger_traffic.csv) · [官方英文字段说明](https://www.immd.gov.hk/opendata/eng/transport/immigration_clearance/data_specification_for_statistics_on_daily_passenger_traffic.pdf) · [DATA.GOV.HK 使用条款](https://data.gov.hk/en/terms-and-conditions)

| 官方字段（英文版） | 项目字段 | 说明 |
| --- | --- | --- |
| Date | `date` | 观测日期，统一为 `YYYY-MM-DD` |
| Control Point | `control_point` | Lo Wu、Lok Ma Chau Spur Line、Shenzhen Bay |
| Arrival / Departure | `direction` | `arrival` 为入境香港，`departure` 为出境香港 |
| Hong Kong Residents | `hong_kong_residents` | 香港居民人次 |
| Mainland Visitors | `mainland_visitors` | 内地访客人次 |
| Other Visitors | `other_visitors` | 其他访客人次 |
| Total | `passengers` | 对应日期、口岸和方向的总人次 |

### 客流清洗交付（Issue #1）

[`passenger_daily.csv`](passenger_daily.csv) 已交付，UTF-8、逗号分隔、LF 换行，按 `date + control_point + direction` 升序排列。日期为文本 `YYYY-MM-DD`，四个人次字段均为非负整数，单位为人次；入境和出境以香港为参照。`Lok Ma Chau Spur Line` 是落马洲支线，不包含 `Lok Ma Chau`。

2026-11-23 下载的官方原表覆盖 2021-01-01 至 2026-11-22。清洗表仅保留项目区间 2024-01-01 至 2026-10-31，共 **1,035 天、6,210 条**，六个口岸方向组合各 1,035 条。主键无重复、日期无缺报，四个人次字段无缺失或零值，三类旅客之和逐行等于总人次。只进行筛选、日期格式转换、方向映射和排序，未填补、删去极端值或修改人次。

- [核验说明](../docs/数据核验/客流核验说明.md)：清洗口径、分组覆盖、抽查、异常处理、发布时间的证据与限制，以及交付大小。
- [`passenger_audit.json`](passenger_audit.json)：由脚本生成的覆盖、质量、分组统计和输出校验值。
- [`raw/statistics_on_daily_passenger_traffic.csv.gz`](raw/statistics_on_daily_passenger_traffic.csv.gz)：完整官方 CSV 的无损压缩快照，解压后保留原始字节。
- [`raw/passenger_source.json`](raw/passenger_source.json)：官方链接、香港时间下载时刻、HTTP 响应时间、Last-Modified、大小和 SHA-256。
- [`passenger_release_evidence.json`](passenger_release_evidence.json)：2026-10-01 至 10-04 的官方历史快照归档时间及最新日期的六条客流。

在仓库根目录运行 `python "code/数据准备/clean_passenger.py"` 可离线重建。用 `python "code/数据准备/clean_passenger.py" --check` 核对原始快照和交付内容。显式加 `--download` 才会联网刷新原始快照，刷新后需重新审阅核验说明。完整命令见[代码说明](../code/README.md)。

历史快照样本支持预测目标日 D 时，在 D−1 日 18:00 暂用 D−2 及更早客流。每日固定首发时刻、全区间延迟和历史修订仍未确认，不能将本次下载的修订后历史表等同于当时可见版本，详见核验说明。

## 假期与调休

[`holidays.csv`](holidays.csv) 为 UTF-8 CSV，按 `date` 升序排列，覆盖 2024-01-01 至 2026-11-01（含首尾），每个日期一行。客流表可按 `date` 多对一连接，同一日期的各口岸和方向共用这些标记。2026-11-01 按项目口径标记为普通周日，供定版预警判断 2026-10-31 的假期前后特征。

- 香港公众假期及补假。 [2024 年公告](https://www.info.gov.hk/gia/general/202305/25/P2023052500209.htm) · [2025 年公告](https://www.info.gov.hk/gia/general/202405/03/P2024043000414.htm) · [2026 年公告](https://www.info.gov.hk/gia/general/202505/16/P2025051300354.htm)
- 内地放假与调休补班。 [2024 年国务院办公厅通知](https://app.www.gov.cn/govdata/gov/202310/25/508678/article.html) · [2025 年国务院公报，第 23 页](https://www.gov.cn/gongbao/2024/issue_11726/material/gwygb202433.pdf#page=23) · [2026 年国务院公报，第 17–18 页](https://www.gov.cn/gongbao/2025/issue_12406/material/gwygb202532.pdf#page=17)

| 字段 | 口径 |
| --- | --- |
| `date` | 本地日历日期，格式为 `YYYY-MM-DD` |
| `hk_holiday` | 香港年度公告逐项列出的公众假期或补假为 `1`，其余为 `0`。公告中的通用星期日条目由 `is_weekend` 表示，遇星期日顺延的节日按公告所列的补假日期标记 |
| `mainland_holiday` | 国务院办公厅公告所列连休区间内为 `1`，含区间内的周末，其余为 `0`。2024 年端午节与周末连休按 6 月 8–10 日记录。[中国政府网英文日历](https://english.www.gov.cn/policies/latestreleases/202310/25/content_WS65387be8c6d0868f4e8e0a04.html) |
| `mainland_makeup_workday` | 内地公告明确指定补班的日期为 `1`，其余为 `0` |
| `is_weekend` | 星期六、星期日为 `1`，周一至周五为 `0`。与两地假期及内地补班标记独立 |
| `hk_holiday_name`、`mainland_holiday_name` | 对应的假期名称。内地 2025 年国庆节、中秋节按公告使用同一假期名称 |
| `mainland_makeup_workday_for` | 内地补班对应的假期名称 |
| `hk_source_url`、`mainland_source_url` | 两地假期或内地补班的官方公告链接。未标记的地区名称和链接字段为空 |

### 日历核验

| 覆盖年份 | 日历天数 | 香港公众假期及补假 | 内地放假 | 内地调休补班 |
| --- | ---: | ---: | ---: | ---: |
| 2024 | 366 | 17 | 30 | 8 |
| 2025 | 365 | 17 | 28 | 5 |
| 2026（截至 10 月 31 日） | 304 | 15 | 33 | 6 |
| 合计 | 1,035 | 49 | 91 | 19 |

逐日检查了日期顺序、唯一性和连续性，根据上面的官方公告核对了假期及补班日期。以下几处在合表后可用于抽查。

- 2024-02-11 为星期日，香港农历年初二顺延对应的补假记在 2024-02-13（农历年初四）。2024-02-09 内地除夕仅为公告鼓励安排休息的日期，内地放假标记为 `0`。
- 2025-09-28、2025-10-11 为内地调休补班。内地国庆节、中秋节连休为 10 月 1–8 日，香港「中秋節翌日」为 10 月 7 日。
- 2026-04-06 香港清明节补假和 2026-04-07 香港复活节星期一增补假各占一行。2026-05-25 和 2026-10-19 分别为香港佛诞、重阳节补假。2026-09-20 和 2026-10-10 为内地国庆节调休补班。

在仓库根目录运行 `python "code/数据准备/build_holidays.py"` 可离线重建日历。运行 `python "code/数据准备/build_holidays.py" --check` 可检查现有 CSV 是否与脚本一致。

## 天气数据（Issue #10）

项目使用的天气特征为次日显著降雨概率 `forecast_psr`。逐日天气来源表按目标日记录该预报及其发布时间和归档时间。官方原始文件的链接与校验值列在来源清单中。 [逐日天气来源表](weather_daily.csv) · [天气来源清单](weather_sources.json)

- 次日显著降雨概率来自香港天文台九天预报的 RSS 历史归档。对目标日 D，从 D−1 当天的归档中选截至香港时间 18:00 已发布且已归档的最新版本，读取 D 日的等级。显著降雨指全港普遍日雨量达 10 毫米或以上。受归档频率影响，选中的版本可能早于当时的最新预报。 [九天预报 RSS](https://data.gov.hk/en-data/dataset/hk-hko-rss-9-day-weather-forecast/resource/655202ef-aef7-4ad6-8c1b-f75878cd3ebe) · [显著降雨概率定义](https://www.hko.gov.hk/en/education/weather/rain/00568-Q-%26-A-for-Probability-of-Significant-Rain.html)

2024-12-20 的前一天只有 21:20 的预报归档，该目标日的降雨预报留空。 [天气关联试验及原始数据重建方法](../docs/探索分析/天气关联/天气与客流.md)

## 分析主表（Issue #3、#10、#12）

分析主表以客流为左表，按目标日 `date` 多对一连接日历和次日显著降雨概率，再应用下文的客流筛选规则。共 **1,032 个有记录日期、6,182 行、17 列**，起止日期为 2024-01-01 至 2026-10-31，按 `date + control_point + direction` 升序排列，UTF-8 无 BOM、LF 换行。 [分析主表](traffic_calendar.csv)

| 字段组 | 列及口径 |
| --- | --- |
| 客流 7 列 | `date`、`control_point`、`direction`、`hong_kong_residents`、`mainland_visitors`、`other_visitors`、`passengers`。人次以原始单位计 |
| 日历标记 4 列 | `hk_holiday`、`mainland_holiday`、`mainland_makeup_workday`、`is_weekend`。均为 `0` 或 `1` |
| 日历名称 3 列 | `hk_holiday_name`、`mainland_holiday_name`、`mainland_makeup_workday_for`。对应标记为 `0` 时留空 |
| 日历来源 2 列 | `hk_source_url`、`mainland_source_url`。有对应假期或补班时保留官方链接 |
| 次日显著降雨概率 `forecast_psr` | 主表唯一的天气字段。保留天文台五档 `Low`、`Medium Low`、`Medium`、`Medium High`、`High`，分别为低、中低、中等、中高、高。覆盖 1,031 天、6,176 行，2024-12-20 的六行留空 |

日历和逐日天气各含 1,035 个唯一日期。筛选前，合表有 6,210 个唯一主键，客流与日历字段与 #4 复核的表逐行逐列相同。筛选后的保留记录按主键逐行比对，客流、日历和降雨值均与合表结果一致。

[`traffic_calendar_audit.json`](traffic_calendar_audit.json) 记录版本校验值、降雨预报覆盖和逐行排除明细。原客流与日历的复核依据见[分析表独立复核与建模交接](../docs/数据核验/分析表独立复核与建模交接.md)。

本行 `date` 是预测目标日。`passengers` 为该日回归的实际值，日历和降雨预报按同一目标日对齐。历史客流暂用 D−2 及更早且已发布的记录。高客流标签和训练期阈值由后续建模阶段生成。

## 常态客流筛选（Issue #12）

检查训练和验证区间的客流时，按口岸、方向和日期类型发现部分记录明显偏低。查阅香港天文台公开月报，发现这些低值中的一部分出现在八号或以上信号生效的日期。月报的警告生效区间用于核对发生低客流的当天。 [2024 年 9 月月报](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2024/mws202409.htm) · [2024 年 11 月月报](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2024/mws202411.htm) · [2025 年 7 月月报](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2025/mws202507.htm) · [2025 年 9 月月报](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2025/mws202509.htm)

在 2024-01-01 至 2026-05-31 的训练和验证区间内，排除同时符合以下两项的记录。

1. 该口岸、该方向的实测客流低于同类普通工作日或周末的箱线图下界 $Q_1 - 1.5(Q_3 - Q_1)$。下界按口岸、方向和 `is_weekend` 分组，以训练区间内未达八号、无两地放假和内地补班的日期计算，四分位数用线性插值。
2. 香港天文台记录显示，客流发生日实际挂过八号或以上信号。筛选脚本按目标日期查阅逐日天气来源表中的核对值 `tc_signal_on_date`。

下列 28 行同时满足两个条件，其中训练期 13 行、验证期 15 行。行号按筛选前的合表顺序计算，表头为第 1 行。

| 客流日期 | 当天最高信号 | 筛选前的行号 | 排除行数 |
| --- | ---: | --- | ---: |
| 2024-09-05 | 8 | 1490、1492 | 2 |
| 2024-09-06 | 8 | 1496、1498–1500 | 4 |
| 2024-11-14 | 8 | 1912 | 1 |
| 2025-07-20 | 10 | 3398–3403 | 6 |
| 2025-09-08 | 8 | 3699–3701 | 3 |
| 2025-09-23 | 8 | 3788–3793 | 6 |
| 2025-09-24 | 10 | 3794–3799 | 6 |

2025-07-20、2025-09-23 和 2025-09-24 的六条记录均被筛出，其他日期保留通过筛选的记录。测试区间从 2026-06-01 开始，留作 #14。历史客流从 `passenger_daily.csv` 按实际日期、口岸和方向查取。主表的 SHA-256 为 `9de67f4443b4e57a25f27d4e834a0a99e0747b41a9d28f47b3f5d32662561198`。

在仓库根目录运行以下命令，从仓库内三张来源表重建和核验主表。脚本仅依赖 Python 3.10+ 标准库。

```powershell
python -B "code/数据准备/merge_traffic_calendar.py"
python -B "code/数据准备/merge_traffic_calendar.py" --check
```

## 数据文件

| 文件名 | 内容 |
| --- | --- |
| `passenger_daily.csv` | 三个口岸按日期和方向清洗后的客流数据 |
| `holidays.csv` | 每日的 `date`、`hk_holiday`、`mainland_holiday`、`mainland_makeup_workday`，记录节假日名称和来源 |
| `weather_daily.csv`、`weather_sources.json` | 降雨预报和供历史案例核查的天气资料及其来源清单 |
| `traffic_calendar.csv`、`traffic_calendar_audit.json` | 排除训练和验证区间共 28 条强台风低客流记录后的分析主表及核验结果，天气字段为显著降雨概率 |

## 数据交接的核验要求

1. 观测区间共 1,035 天。三个口岸和两个方向全部齐全时应有 **6,210 条**。检查实际覆盖、日期断点和 `date + control_point + direction` 的唯一性，并列出异常记录。
2. 检查人次为非负整数，核对三类旅客之和与总人次。区分真实零值和缺报。对重复、缺失或异常的处理保留记录。
3. 抽查两地假期和调休补班日期与公告一致，确认按日期合表后客流记录没有重复或丢失。
4. 核对官方数据的实际发布时间。做历史回测时，按香港时间 D−1 日 18:00 核对降雨预报的发布与归档时间，以及历史客流的可得性。
5. 提交数据来源、字段说明、可复现的清洗脚本、核验结论与项目使用的数据。交付的数据文件合计控制在 **10 MB 以内**。

客流全量快照有 63,678 条。分析主表有 535,897 字节，合表核验 JSON 有 9,990 字节。当前 `data/` 下 CSV、JSON 和压缩原始数据共 **1,670,605 字节**（约 1.67 MB），低于 10 MB。
