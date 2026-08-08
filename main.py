#!/usr/bin/env python3
"""
Wi-Fi Spectrum Analyzer Simulator - Main Launcher
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Executes the desktop application. Supports command-line options for forced simulation mode
or custom scan intervals.

Usage:
    python main.py [--simulated] [--interval 3.0]
"""

import sys
import argparse
from PyQt6.QtWidgets import QApplication
from wifi_analyzer.gui import SpectrumAnalyzerWindow


def main():
    import os, glob
    # Suppress Qt DBus theme warnings if DBus session is missing when running under sudo
    if "QT_LOGGING_RULES" not in os.environ:
        os.environ["QT_LOGGING_RULES"] = "qt.qpa.theme.dbus=false;qt.qpa.theme.gnome=false"

    if "DBUS_SESSION_BUS_ADDRESS" not in os.environ:
        user_buses = glob.glob("/run/user/*/bus")
        if user_buses:
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={user_buses[0]}"

    parser = argparse.ArgumentParser(description="Wi-Fi Spectrum Analyzer Simulator (PyQt6/PyQtGraph)")
    parser.add_argument(
        "-s", "--simulated", action="store_true",
        help="Force simulated synthetic AP mode (ideal for testing without Wi-Fi card or in VMs)"
    )
    parser.add_argument(
        "-i", "--interval", type=float, default=3.0,
        help="Scan interval loop in seconds (default: 3.0)"
    )

    args = parser.parse_args()

    # Initialize Qt Application
    app = QApplication(sys.argv)
    app.setApplicationName("Wi-Fi Spectrum Analyzer Simulator")
    app.setStyle("Fusion")

    window = SpectrumAnalyzerWindow(force_simulated=args.simulated, scan_interval=args.interval)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
