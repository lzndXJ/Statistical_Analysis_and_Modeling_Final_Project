"""Generate the Shenzhen Bay arrival validation chart."""

from 公共.客流折线 import plot_port_direction


if __name__ == "__main__":
    plot_port_direction("Shenzhen Bay", "arrival")
