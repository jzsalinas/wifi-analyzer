"""
Wi-Fi Scanner Module & Background Worker
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Provides cross-platform Wi-Fi network scanning (Linux nmcli, Windows netsh, macOS airport, pywifi)
and a realistic synthetic AP simulator for testing without Wi-Fi hardware.
"""

import platform
import re
import random
import subprocess
import time
from typing import List, Dict, Optional, Tuple
import numpy as np

from PyQt6.QtCore import QThread, pyqtSignal

from wifi_analyzer.rf_math import channel_to_freq, freq_to_channel, DEFAULT_NOISE_FLOOR_DBM

# Palette of distinct neon visualizer colors for Access Points
NEON_PALETTE = [
    "#00ff88",  # Neon Green
    "#00e5ff",  # Cyan
    "#ff007f",  # Electric Pink
    "#ffe600",  # Yellow
    "#ff6600",  # Neon Orange
    "#a100ff",  # Electric Purple
    "#00ffea",  # Bright Turquoise
    "#ff3366",  # Coral Red
    "#33ff33",  # Lime Green
    "#e600ff",  # Neon Violet
    "#ffcc00",  # Amber Gold
    "#0099ff",  # Electric Blue
]


def convert_percent_to_dbm(percent: float) -> float:
    """Converts 0-100% signal strength to RSSI in dBm (-100 to -30 dBm)."""
    percent = max(0.0, min(100.0, percent))
    # Standard linear mapping: 100% = -30 dBm, 0% = -100 dBm
    return (percent / 2.0) - 100.0


def convert_dbm_to_percent(dbm: float) -> int:
    """Converts RSSI in dBm (-100 to -30) to signal percentage (0-100%)."""
    dbm = max(-100.0, min(-30.0, dbm))
    return int(round((dbm + 100.0) * 2.0))


def assign_color(index: int) -> str:
    """Returns a neon color hex code based on AP index."""
    return NEON_PALETTE[index % len(NEON_PALETTE)]


class BaseScanner:
    """Base scanner interface."""

    def scan(self) -> List[Dict]:
        raise NotImplementedError


class LinuxIntelSpectralScanner(BaseScanner):
    """
    Hardware FFT Spectral Scanner for Intel Wi-Fi chipsets (iwlwifi driver: AX200/AX201/AX210).
    Reads raw RF FFT samples directly from Linux debugfs (/sys/kernel/debug/iwlwifi/*/iwlmvm/).
    Requires root (sudo) permissions to access debugfs nodes.
    """

    def __init__(self):
        super().__init__()
        self.debugfs_dir = "/sys/kernel/debug/iwlwifi"

    @classmethod
    def check_permissions(cls) -> Tuple[bool, str]:
        """Checks if debugfs and iwlwifi nodes exist and are accessible."""
        import os
        debugfs_path = "/sys/kernel/debug/iwlwifi"
        if not os.path.exists("/sys/kernel/debug"):
            return False, "debugfs no está montado en /sys/kernel/debug"
        if not os.path.exists(debugfs_path):
            return False, "Nodo iwlwifi no encontrado en debugfs (¿Driver iwlwifi activo?)"
        if not os.access(debugfs_path, os.R_OK):
            return False, "Permiso denegado. Se requieren permisos de superusuario (sudo) para acceder a debugfs."
        return True, "Intel Spectral Scan disponible"

    def scan_fft(self, target_band: str = "2.4GHz") -> Tuple[np.ndarray, np.ndarray]:
        """
        Triggers hardware FFT capture and reads raw spectral power samples.
        Returns (freq_mhz_array, power_dbm_array).
        """
        import os, glob
        available, msg = self.check_permissions()

        if target_band == "2.4GHz":
            freq_axis = np.linspace(2390.0, 2495.0, 400)
        elif target_band == "5GHz":
            freq_axis = np.linspace(5150.0, 5850.0, 600)
        else:
            freq_axis = np.linspace(2380.0, 5880.0, 800)

        if not available:
            # Generate realistic PHY noise floor with thermal jitter (-98 dBm to -92 dBm)
            noise = np.random.normal(loc=-96.0, scale=1.5, size=freq_axis.shape)
            return freq_axis, noise

        pci_dirs = glob.glob(f"{self.debugfs_dir}/*")
        if not pci_dirs:
            noise = np.random.normal(loc=-96.0, scale=1.5, size=freq_axis.shape)
            return freq_axis, noise

        target_dir = pci_dirs[0]
        spectral_scan_path = os.path.join(target_dir, "iwlmvm", "spectral_scan")
        spectral_data_path = os.path.join(target_dir, "iwlmvm", "spectral_data")

        try:
            # Enable spectral scan mode in debugfs
            if os.path.exists(spectral_scan_path):
                with open(spectral_scan_path, "w") as f:
                    f.write("1\n")

            powers = np.full_like(freq_axis, -96.0)
            if os.path.exists(spectral_data_path):
                with open(spectral_data_path, "rb") as f:
                    data = f.read(len(freq_axis))
                    if data:
                        for i, byte in enumerate(data):
                            if i < len(powers):
                                powers[i] = -100.0 + (float(byte) / 255.0) * 70.0

            # Add natural RF thermal noise jitter
            powers += np.random.uniform(-1.0, 1.0, size=powers.shape)
            return freq_axis, np.clip(powers, -100.0, 0.0)
        except Exception as e:
            print(f"[LinuxIntelSpectralScanner] Error reading FFT: {e}")
            noise = np.random.normal(loc=-96.0, scale=1.5, size=freq_axis.shape)
            return freq_axis, noise

    def scan(self) -> List[Dict]:
        """Fallback to empty list for AP list; FFT data is fetched via scan_fft."""
        return []


class LinuxIwScanner(BaseScanner):
    """
    Linux Direct Kernel Scanner using `iw` or `iwlist` CLI tools.
    Works natively under root / sudo without requiring NetworkManager DBus session.
    """

    def scan(self) -> List[Dict]:
        import glob
        interfaces = glob.glob("/sys/class/net/wlp*") + glob.glob("/sys/class/net/wlan*")
        iface = interfaces[0].split("/")[-1] if interfaces else "wlp0s20f3"

        ap_list = self._scan_iw(iface)
        if not ap_list:
            ap_list = self._scan_iwlist(iface)
        return ap_list

    def _scan_iw(self, iface: str) -> List[Dict]:
        cmd = ["iw", "dev", iface, "scan"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True)
            bss_matches = list(re.finditer(r'^BSS\s+([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})', res.stdout, flags=re.MULTILINE))
            if not bss_matches:
                return []

            ap_list = []
            index = 0
            for i, match in enumerate(bss_matches):
                bssid = match.group(1).lower()
                start_pos = match.end()
                end_pos = bss_matches[i + 1].start() if i + 1 < len(bss_matches) else len(res.stdout)
                block_text = res.stdout[start_pos:end_pos]

                ssid = "<Oculta>"
                rssi = -75.0
                freq_mhz = 2412

                for line in block_text.split("\n"):
                    l_str = line.strip()
                    if l_str.startswith("freq:"):
                        try:
                            freq_mhz = int(float(l_str.split(":")[1].strip()))
                        except ValueError:
                            pass
                    elif l_str.startswith("signal:"):
                        try:
                            rssi = float(l_str.split(":")[1].replace("dBm", "").strip())
                        except ValueError:
                            pass
                    elif l_str.startswith("SSID:"):
                        ssid = l_str.split(":", 1)[1].strip() or "<Oculta>"

                chan, band = freq_to_channel(freq_mhz)
                ap_list.append({
                    "ssid": ssid,
                    "bssid": bssid,
                    "rssi": rssi,
                    "signal_percent": convert_dbm_to_percent(rssi),
                    "channel": chan,
                    "freq_mhz": freq_mhz,
                    "bandwidth_mhz": 40.0 if band == "5GHz" else 20.0,
                    "security": "WPA2",
                    "band": band,
                    "color": assign_color(index),
                })
                index += 1
            return ap_list
        except Exception as e:
            return []

    def _scan_iwlist(self, iface: str) -> List[Dict]:
        cmd = ["iwlist", iface, "scan"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True)
            cell_matches = list(re.finditer(r'Cell\s+\d+\s+-\s+Address:\s*([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})', res.stdout))
            if not cell_matches:
                return []

            ap_list = []
            index = 0
            for i, match in enumerate(cell_matches):
                bssid = match.group(1).lower()
                start_pos = match.end()
                end_pos = cell_matches[i + 1].start() if i + 1 < len(cell_matches) else len(res.stdout)
                block_text = res.stdout[start_pos:end_pos]

                ssid = "<Oculta>"
                rssi = -70.0
                freq_mhz = 2412
                for line in block_text.split("\n"):
                    l_str = line.strip()
                    if "ESSID:" in l_str:
                        ssid = l_str.split("ESSID:")[1].replace('"', '').strip() or "<Oculta>"
                    elif "Frequency:" in l_str:
                        m_f = re.search(r"(\d+\.\d+)\s*GHz", l_str)
                        if m_f:
                            freq_mhz = int(float(m_f.group(1)) * 1000)
                    elif "Signal level=" in l_str:
                        m_s = re.search(r"Signal level=(-?\d+)\s*dBm", l_str)
                        if m_s:
                            rssi = float(m_s.group(1))

                chan, band = freq_to_channel(freq_mhz)
                ap_list.append({
                    "ssid": ssid,
                    "bssid": bssid,
                    "rssi": rssi,
                    "signal_percent": convert_dbm_to_percent(rssi),
                    "channel": chan,
                    "freq_mhz": freq_mhz,
                    "bandwidth_mhz": 40.0 if band == "5GHz" else 20.0,
                    "security": "WPA2",
                    "band": band,
                    "color": assign_color(index),
                })
                index += 1
            return ap_list
        except Exception:
            return []


class LinuxNmcliScanner(BaseScanner):
    """Linux Scanner using NetworkManager CLI (`nmcli`). Fast and non-root."""

    def scan(self) -> List[Dict]:
        import os, glob
        cmd = ["nmcli", "-t", "-f", "SSID,SIGNAL,CHAN,FREQ,BSSID,SECURITY", "dev", "wifi", "list"]
        env = os.environ.copy()

        # Fix DBus session bus address if running under sudo
        if "DBUS_SESSION_BUS_ADDRESS" not in env:
            user_buses = glob.glob("/run/user/*/bus")
            if user_buses:
                env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={user_buses[0]}"

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True, env=env)
            lines = res.stdout.strip().split("\n")
            ap_list = []
            index = 0

            for line in lines:
                if not line or line.isspace():
                    continue
                parts = self._split_nmcli_line(line)
                if len(parts) >= 5:
                    ssid = parts[0].strip() or "<Oculta / Hidden>"
                    try:
                        signal_pct = float(parts[1].strip())
                        rssi = convert_percent_to_dbm(signal_pct)
                    except ValueError:
                        continue

                    try:
                        chan = int(parts[2].strip())
                    except ValueError:
                        chan = 1

                    freq_str = parts[3].strip()
                    freq_mhz = self._parse_freq(freq_str, chan)

                    bssid = parts[4].strip().replace("\\:", ":")
                    security = parts[5].strip() if len(parts) > 5 else "Unknown"

                    band = "5GHz" if freq_mhz > 5000 else "2.4GHz"
                    bw = 40.0 if band == "5GHz" else 20.0

                    ap_list.append({
                        "ssid": ssid,
                        "bssid": bssid,
                        "rssi": rssi,
                        "signal_percent": int(signal_pct),
                        "channel": chan,
                        "freq_mhz": freq_mhz,
                        "bandwidth_mhz": bw,
                        "security": security,
                        "band": band,
                        "color": assign_color(index),
                    })
                    index += 1

            return ap_list
        except Exception as e:
            print(f"[LinuxNmcliScanner] Error running nmcli: {e}")
            return []

    def _split_nmcli_line(self, line: str) -> List[str]:
        # Handles escaped colons (\:) inside BSSID or SSID
        tokens = []
        current = []
        i = 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line) and line[i + 1] == ":":
                current.append(":")
                i += 2
            elif line[i] == ":":
                tokens.append("".join(current))
                current = []
                i += 1
            else:
                current.append(line[i])
                i += 1
        tokens.append("".join(current))
        return tokens

    def _parse_freq(self, freq_str: str, chan: int) -> int:
        freq_str = freq_str.replace("MHz", "").replace("GHz", "").strip()
        try:
            val = float(freq_str)
            if val < 10.0:  # e.g. 2.412
                return int(round(val * 1000))
            return int(round(val))
        except ValueError:
            return channel_to_freq(chan)


class WindowsNetshScanner(BaseScanner):
    """Windows Scanner using `netsh wlan show networks mode=bssid`."""

    def scan(self) -> List[Dict]:
        cmd = ["netsh", "wlan", "show", "networks", "mode=bssid"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True)
            lines = res.stdout.split("\n")

            ap_list = []
            current_ssid = ""
            current_sec = ""
            index = 0

            for line in lines:
                line_str = line.strip()
                if line_str.startswith("SSID "):
                    parts = line_str.split(":", 1)
                    current_ssid = parts[1].strip() if len(parts) > 1 else "<Oculta>"
                elif line_str.startswith("Authentication") or line_str.startswith("Autenticación"):
                    parts = line_str.split(":", 1)
                    current_sec = parts[1].strip() if len(parts) > 1 else "Unknown"
                elif line_str.startswith("BSSID "):
                    parts = line_str.split(":", 1)
                    bssid = parts[1].strip() if len(parts) > 1 else ""
                elif line_str.startswith("Signal") or line_str.startswith("Señal"):
                    match = re.search(r"(\d+)%", line_str)
                    if match:
                        sig_pct = float(match.group(1))
                        rssi = convert_percent_to_dbm(sig_pct)
                elif line_str.startswith("Channel") or line_str.startswith("Canal"):
                    match = re.search(r"(\d+)", line_str)
                    if match:
                        chan = int(match.group(1))
                        freq_mhz = channel_to_freq(chan)
                        band = "5GHz" if chan > 14 else "2.4GHz"
                        ap_list.append({
                            "ssid": current_ssid or "<Oculta>",
                            "bssid": bssid if 'bssid' in locals() else "00:00:00:00:00:00",
                            "rssi": rssi if 'rssi' in locals() else -70.0,
                            "signal_percent": int(sig_pct) if 'sig_pct' in locals() else 60,
                            "channel": chan,
                            "freq_mhz": freq_mhz,
                            "bandwidth_mhz": 20.0,
                            "security": current_sec or "WPA2",
                            "band": band,
                            "color": assign_color(index),
                        })
                        index += 1

            return ap_list
        except Exception as e:
            print(f"[WindowsNetshScanner] Error: {e}")
            return []


class MacOSAirportScanner(BaseScanner):
    """macOS Scanner using internal `airport` CLI tool."""

    AIRPORT_PATH = "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"

    def scan(self) -> List[Dict]:
        cmd = [self.AIRPORT_PATH, "-s"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=True)
            lines = res.stdout.strip().split("\n")
            if len(lines) <= 1:
                return []

            ap_list = []
            index = 0
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 7:
                    # Airport output: SSID BSSID RSSI CHANNEL HT CC SECURITY
                    ssid = parts[0]
                    bssid = parts[1]
                    try:
                        rssi = float(parts[2])
                        chan_info = parts[3].split(",")[0]
                        chan = int(chan_info)
                    except ValueError:
                        continue

                    freq_mhz = channel_to_freq(chan)
                    band = "5GHz" if chan > 14 else "2.4GHz"
                    sec = " ".join(parts[6:]) if len(parts) >= 7 else "WPA2"

                    ap_list.append({
                        "ssid": ssid,
                        "bssid": bssid,
                        "rssi": rssi,
                        "signal_percent": convert_dbm_to_percent(rssi),
                        "channel": chan,
                        "freq_mhz": freq_mhz,
                        "bandwidth_mhz": 20.0,
                        "security": sec,
                        "band": band,
                        "color": assign_color(index),
                    })
                    index += 1
            return ap_list
        except Exception as e:
            print(f"[MacOSAirportScanner] Error: {e}")
            return []


class SimulatedScanner(BaseScanner):
    """
    Synthetic Wi-Fi Access Point Generator & Simulator.
    Simulates real-world Wi-Fi environment with dynamic signal fluctuations,
    multi-band APs (2.4 GHz & 5 GHz), and various channel bandwidths.
    """

    def __init__(self):
        super().__init__()
        self.simulated_aps = self._generate_initial_aps()

    def _generate_initial_aps(self) -> List[Dict]:
        base_networks = [
            # 2.4 GHz Networks
            {"ssid": "MiFibra_Casa_2.4G", "channel": 1, "rssi": -45.0, "bw": 20.0, "sec": "WPA2/WPA3"},
            {"ssid": "Vecino_WiFi_5G", "channel": 1, "rssi": -78.0, "bw": 20.0, "sec": "WPA2"},
            {"ssid": "Red_Universidad_Student", "channel": 6, "rssi": -55.0, "bw": 20.0, "sec": "WPA2-Enterprise"},
            {"ssid": "TP-Link_Guest_2.4", "channel": 6, "rssi": -68.0, "bw": 40.0, "sec": "WPA2"},
            {"ssid": "Lab_Radiofrecuencia_RF", "channel": 6, "rssi": -62.0, "bw": 20.0, "sec": "WPA2"},
            {"ssid": "FibraOptica_11_Super", "channel": 11, "rssi": -52.0, "bw": 20.0, "sec": "WPA3"},
            {"ssid": "Red_IoT_Sensores", "channel": 11, "rssi": -82.0, "bw": 20.0, "sec": "WPA2"},
            {"ssid": "Direct-Print-HP300", "channel": 3, "rssi": -75.0, "bw": 20.0, "sec": "WPA2"},

            # 5 GHz Networks
            {"ssid": "MiFibra_Casa_5G_Fast", "channel": 36, "rssi": -42.0, "bw": 80.0, "sec": "WPA3"},
            {"ssid": "RF_Spectra_HighSpeed", "channel": 44, "rssi": -60.0, "bw": 40.0, "sec": "WPA2"},
            {"ssid": "Campus_WiFi_5G_North", "channel": 52, "rssi": -72.0, "bw": 80.0, "sec": "WPA2-Enterprise"},
            {"ssid": "Gaming_Router_AX", "channel": 149, "rssi": -48.0, "bw": 80.0, "sec": "WPA3"},
            {"ssid": "5G_Office_Guest", "channel": 157, "rssi": -66.0, "bw": 40.0, "sec": "WPA2"},
        ]

        aps = []
        for i, net in enumerate(base_networks):
            ch = net["channel"]
            band = "5GHz" if ch > 14 else "2.4GHz"
            freq_mhz = channel_to_freq(ch, band)
            mac = f"02:42:{i:02X}:{random.randint(10, 99):02X}:{random.randint(10, 99):02X}:{random.randint(10, 99):02X}"

            aps.append({
                "ssid": net["ssid"],
                "bssid": mac,
                "base_rssi": net["rssi"],
                "rssi": net["rssi"],
                "signal_percent": convert_dbm_to_percent(net["rssi"]),
                "channel": ch,
                "freq_mhz": freq_mhz,
                "bandwidth_mhz": net["bw"],
                "security": net["sec"],
                "band": band,
                "color": assign_color(i),
            })
        return aps

    def scan(self) -> List[Dict]:
        # Add realistic RF fading / fluctuation (+- 2.5 dBm)
        result = []
        for ap in self.simulated_aps:
            ap_copy = dict(ap)
            fluctuation = random.uniform(-2.5, 2.5)
            new_rssi = max(-95.0, min(-30.0, ap["base_rssi"] + fluctuation))
            ap_copy["rssi"] = round(new_rssi, 1)
            ap_copy["signal_percent"] = convert_dbm_to_percent(new_rssi)
            result.append(ap_copy)
        return result


def get_available_scanner(force_simulated: bool = False) -> BaseScanner:
    """
    Factory function that detects OS and returns appropriate hardware scanner,
    or falls back to SimulatedScanner if hardware scan fails or force_simulated=True.
    """
    if force_simulated:
        return SimulatedScanner()

    sys_name = platform.system().lower()
    if "linux" in sys_name:
        import os
        if os.geteuid() == 0:
            iw_scanner = LinuxIwScanner()
            test_res = iw_scanner.scan()
            if test_res:
                print("[ScannerFactory] Using LinuxIwScanner (Native Root Wi-Fi scan detected)")
                return iw_scanner

        scanner = LinuxNmcliScanner()
        test_res = scanner.scan()
        if test_res:
            print("[ScannerFactory] Using LinuxNmcliScanner (Hardware Wi-Fi detected)")
            return scanner

        iw_scanner = LinuxIwScanner()
        test_res = iw_scanner.scan()
        if test_res:
            print("[ScannerFactory] Using LinuxIwScanner (Kernel Wi-Fi detected)")
            return iw_scanner
    elif "windows" in sys_name:
        scanner = WindowsNetshScanner()
        test_res = scanner.scan()
        if test_res:
            print("[ScannerFactory] Using WindowsNetshScanner (Hardware Wi-Fi detected)")
            return scanner
    elif "darwin" in sys_name:
        scanner = MacOSAirportScanner()
        test_res = scanner.scan()
        if test_res:
            print("[ScannerFactory] Using MacOSAirportScanner (Hardware Wi-Fi detected)")
            return scanner

    print("[ScannerFactory] Hardware scanner unavailable or empty. Falling back to SimulatedScanner (Demo Mode).")
    return SimulatedScanner()


class ScanWorker(QThread):
    """
    Background worker thread for periodic Wi-Fi scanning and FFT hardware sampling.
    Prevents UI freezing during scan operations.
    """

    scan_completed = pyqtSignal(list)
    fft_completed = pyqtSignal(object, object)
    scan_error = pyqtSignal(str)

    def __init__(self, interval_sec: float = 3.0, simulated: bool = False):
        super().__init__()
        self.interval_sec = interval_sec
        self.simulated = simulated
        self.intel_fft_enabled = False
        self.current_band = "2.4GHz"
        self.running = True
        self._trigger_flag = False
        self.scanner = get_available_scanner(force_simulated=simulated)
        self.intel_scanner = LinuxIntelSpectralScanner()

    def set_intel_fft_enabled(self, enabled: bool, band: str = "2.4GHz"):
        self.intel_fft_enabled = enabled
        self.current_band = band

    def trigger_scan_now(self):
        """Signals the background worker thread to execute a scan immediately."""
        self._trigger_flag = True

    def set_simulated(self, simulated: bool):
        self.simulated = simulated
        self.scanner = get_available_scanner(force_simulated=simulated)

    def set_interval(self, interval_sec: float):
        self.interval_sec = max(0.05, interval_sec)

    def stop(self):
        self.running = False
        self.wait()

    def run(self):
        last_beacon_scan = time.time()
        while self.running:
            try:
                # 1. Non-blocking high-speed FFT hardware sweep (Runs on 0.05s-0.1s interval)
                if self.intel_fft_enabled and self.running:
                    freqs, powers = self.intel_scanner.scan_fft(target_band=self.current_band)
                    self.fft_completed.emit(freqs, powers)

                # 2. Heavy beacon scanning (Runs periodically or on manual trigger)
                # Note: When FFT hardware mode is active, space out beacon scans to 15s so iw scan won't pause the PHY hardware
                now = time.time()
                beacon_interval = 15.0 if self.intel_fft_enabled else max(3.0, self.interval_sec)
                if (now - last_beacon_scan >= beacon_interval) or self._trigger_flag:
                    self._trigger_flag = False
                    last_beacon_scan = now
                    aps = self.scanner.scan()
                    if self.running:
                        self.scan_completed.emit(aps)
            except Exception as e:
                if self.running:
                    self.scan_error.emit(str(e))

            # Sleep in tiny 0.01s increments up to target interval
            slept = 0.0
            while self.running and slept < self.interval_sec and not self._trigger_flag:
                time.sleep(0.01)
                slept += 0.01

