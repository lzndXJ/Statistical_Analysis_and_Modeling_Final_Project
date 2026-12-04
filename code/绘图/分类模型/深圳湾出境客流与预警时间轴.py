"""绘制深圳湾出境验证期的客流与成功预警。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.客流预警时间轴 import plot_port_direction


if __name__ == "__main__":
    plot_port_direction("Shenzhen Bay", "departure", allow_all_groups=True)
