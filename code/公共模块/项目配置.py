"""客流研究的共同口径。日期采用香港当地日历，区间均包含首尾两日。"""

from datetime import date, time, timedelta, timezone
from itertools import product

HKT = timezone(timedelta(hours=8))
FORECAST_CUTOFF = time(18, 0)
START = date(2024, 1, 1)
TRAIN_END = date(2025, 8, 31)
VALIDATION_END = date(2026, 5, 31)
END = date(2026, 10, 31)

# 相邻区间按自然日衔接，最后一个目标日仍需查询翌日是否放假。
DAY = timedelta(days=1)
VALIDATION_START = TRAIN_END + DAY
TEST_START = VALIDATION_END + DAY
CALENDAR_END = END + DAY
VALIDATION_CHECK_START = date(2026, 3, 1)  # 验证期内分段比较预警配置
if not START <= TRAIN_END < VALIDATION_CHECK_START <= VALIDATION_END < END:
    raise ValueError("研究日期和训练、验证、测试的区间顺序不正确")

# 顺序决定回归参照组、类别编号和输出表行序。
PORT_NAMES = {"Lo Wu": "罗湖", "Lok Ma Chau Spur Line": "落马洲支线", "Shenzhen Bay": "深圳湾"}
POINTS = tuple(PORT_NAMES)
DIRECTIONS = {"Arrival": "arrival", "Departure": "departure"}
DIRECTION_NAMES = {"arrival": "入境", "departure": "出境"}
DIRECTION_LEVELS = tuple(DIRECTIONS.values())
GROUPS = tuple(product(POINTS, DIRECTION_LEVELS))
GROUP_CODES = {group: code for code, group in enumerate(GROUPS)}

GROUP_FIELDS = ["control_point", "direction"]
KEY = ["date", *GROUP_FIELDS]
HOLIDAY_FIELDS = ["hk_holiday", "mainland_holiday"]
HOLIDAY_FLAGS = [*HOLIDAY_FIELDS, "mainland_makeup_workday"]
CALENDAR_FLAGS = [*HOLIDAY_FLAGS, "is_weekend"]
HISTORY_FIELDS = ["lag_2", "lag_7", "mean_d2_d8"]
HIGH_TRAFFIC_PERCENTILE = 80
QUANTILE_FIELD = f"training_q{HIGH_TRAFFIC_PERCENTILE}"

# 天文台原始等级由低到高排列。二档模型将分界等级及以上合为一组。
PSR_NAMES = {"Low": "低", "Medium Low": "中低", "Medium": "中", "Medium High": "中高", "High": "高"}
PSR_LEVELS = tuple(PSR_NAMES)
PSR_CODES = {level: i for i, level in enumerate(PSR_LEVELS)}
# 第一项为正式二档方案的分界，另一项用于比较降雨分档。
BINARY_PSR_STARTS = ("Medium High", "Medium")
HIGH_PSR_START = BINARY_PSR_STARTS[0]
HIGH_PSR = PSR_LEVELS[PSR_CODES[HIGH_PSR_START]:]
HIGH_PSR_LABEL = "或".join(PSR_NAMES[level] for level in HIGH_PSR)
HIGH_PSR_SCOPE = "psr_" + "_or_".join(level.lower().replace(" ", "_") for level in HIGH_PSR)

# 两类模型按同一口径分组，分类指标表使用中文场景名。
SCENARIO_LABELS = {
    "weekend": "周末", "ordinary_weekday": "普通工作日", "ordinary_weekend": "普通周末",
    "hk_holiday": "香港公众假期", "mainland_holiday": "内地放假",
    "either_holiday": "两地至少一地放假", "both_holidays": "两地同时放假",
    "mainland_makeup_workday": "内地补班", HIGH_PSR_SCOPE: f"显著降雨预报{HIGH_PSR_LABEL}",
}
