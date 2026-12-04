"""Generate the Lok Ma Chau Spur Line departure validation chart."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 公共.客流折线 import plot_port_direction


if __name__ == "__main__":
    plot_port_direction("Lok Ma Chau Spur Line", "departure")
