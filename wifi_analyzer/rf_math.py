"""
RF Math & Frequency Calculations Module
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Provides conversion functions between Wi-Fi channels and frequencies,
computes synthetic spectral power curves (Gaussian Bell & OFDM Spectral Mask),
calculates cumulative spectrum occupancy, and determines channel congestion rankings.
"""

from typing import Dict, List, Tuple, Optional
import numpy as np

# Noise Floor baseline in dBm
DEFAULT_NOISE_FLOOR_DBM = -100.0

# 2.4 GHz Channel mapping (MHz)
CHANNELS_2_4GHZ: Dict[int, int] = {
    1: 2412,
    2: 2417,
    3: 2422,
    4: 2427,
    5: 2432,
    6: 2437,
    7: 2442,
    8: 2447,
    9: 2452,
    10: 2457,
    11: 2462,
    12: 2467,
    13: 2472,
    14: 2484,
}

# Standard non-overlapping channels for recommendations
RECOMMENDED_2_4GHZ_CHANNELS = [1, 6, 11]
RECOMMENDED_5GHZ_CHANNELS = [36, 40, 44, 48, 149, 153, 157, 161]


def channel_to_freq_2_4ghz(channel: int) -> int:
    """Returns center frequency in MHz for a 2.4 GHz Wi-Fi channel."""
    return CHANNELS_2_4GHZ.get(channel, 2412 + (channel - 1) * 5 if 1 <= channel <= 13 else 2412)


def channel_to_freq_5ghz(channel: int) -> int:
    """Returns center frequency in MHz for a 5 GHz Wi-Fi channel."""
    # 5 GHz formula: 5000 + 5 * channel (UNII bands)
    return 5000 + 5 * channel


def channel_to_freq(channel: int, band_hint: Optional[str] = None) -> int:
    """
    Converts a channel number to frequency in MHz.
    Automatically distinguishes between 2.4 GHz (1-14) and 5 GHz (34-177).
    """
    if band_hint == "5GHz" or channel > 14:
        return channel_to_freq_5ghz(channel)
    return channel_to_freq_2_4ghz(channel)


def freq_to_channel(freq_mhz: float) -> Tuple[int, str]:
    """
    Converts a frequency in MHz to the closest channel number and band string.
    """
    if 2400 <= freq_mhz <= 2500:
        # Search exact match or closest
        best_ch = 1
        min_diff = float("inf")
        for ch, f in CHANNELS_2_4GHZ.items():
            diff = abs(freq_mhz - f)
            if diff < min_diff:
                min_diff = diff
                best_ch = ch
        return best_ch, "2.4GHz"
    elif 5000 <= freq_mhz <= 5900:
        ch = int(round((freq_mhz - 5000) / 5))
        return ch, "5GHz"
    elif 5925 <= freq_mhz <= 7125:
        ch = int(round((freq_mhz - 5950) / 5))
        return ch, "6GHz"
    return 1, "Unknown"


def generate_gaussian_curve(
    freq_axis: np.ndarray,
    center_freq_mhz: float,
    rssi_dbm: float,
    bandwidth_mhz: float = 20.0,
    noise_floor_dbm: float = DEFAULT_NOISE_FLOOR_DBM,
) -> np.ndarray:
    """
    Generates a Gaussian Bell curve in dBm across the provided frequency axis.

    Parameters:
    - freq_axis: 1D array of frequency points (MHz)
    - center_freq_mhz: Center frequency $f_c$ (MHz)
    - rssi_dbm: Signal peak power (dBm)
    - bandwidth_mhz: Channel bandwidth $W$ (MHz) - FWHM (Full Width at Half Maximum)
    - noise_floor_dbm: Baseline floor (dBm)

    Returns:
    - 1D array of RSSI values in dBm corresponding to freq_axis.
    """
    # Standard deviation sigma such that FWHM equals bandwidth_mhz
    sigma = bandwidth_mhz / (2.0 * np.sqrt(2.0 * np.log(2.0)))  # ~ BW / 2.35482

    # Linear domain power values
    p_peak_lin = 10.0 ** (rssi_dbm / 10.0)
    p_floor_lin = 10.0 ** (noise_floor_dbm / 10.0)
    p_delta_lin = max(0.0, p_peak_lin - p_floor_lin)

    # Gaussian shape in linear domain
    gaussian_lin = p_floor_lin + p_delta_lin * np.exp(-((freq_axis - center_freq_mhz) ** 2) / (2.0 * sigma**2))

    # Convert back to dBm
    curve_dbm = 10.0 * np.log10(gaussian_lin)
    return np.clip(curve_dbm, noise_floor_dbm, 0.0)


def generate_ofdm_mask_curve(
    freq_axis: np.ndarray,
    center_freq_mhz: float,
    rssi_dbm: float,
    bandwidth_mhz: float = 20.0,
    noise_floor_dbm: float = DEFAULT_NOISE_FLOOR_DBM,
) -> np.ndarray:
    """
    Generates an 802.11 OFDM spectral mask (flat-top trapezoid with smooth edges).

    Parameters:
    - freq_axis: 1D array of frequency points (MHz)
    - center_freq_mhz: Center frequency $f_c$ (MHz)
    - rssi_dbm: Signal peak power (dBm)
    - bandwidth_mhz: Passband width (MHz)
    - noise_floor_dbm: Baseline floor (dBm)
    """
    half_bw = bandwidth_mhz / 2.0
    roll_off = bandwidth_mhz * 0.25  # Smooth edge width
    sigma = roll_off / 1.5

    p_peak_lin = 10.0 ** (rssi_dbm / 10.0)
    p_floor_lin = 10.0 ** (noise_floor_dbm / 10.0)
    p_delta_lin = max(0.0, p_peak_lin - p_floor_lin)

    dist = np.abs(freq_axis - center_freq_mhz)

    # Passband: dist <= half_bw -> 1.0; transition: dist > half_bw -> Gaussian decay
    decay_dist = np.maximum(0.0, dist - (half_bw * 0.8))
    factor = np.exp(-(decay_dist**2) / (2.0 * sigma**2))

    mask_lin = p_floor_lin + p_delta_lin * factor
    curve_dbm = 10.0 * np.log10(mask_lin)
    return np.clip(curve_dbm, noise_floor_dbm, 0.0)


def generate_non_wifi_interferer_curve(
    freq_axis: np.ndarray,
    interferer_type: str,
    noise_floor_dbm: float = DEFAULT_NOISE_FLOOR_DBM,
) -> Tuple[np.ndarray, str, float, str]:
    """
    Generates synthetic spectral curve and metadata for non-Wi-Fi ISM band interferers.

    Types supported:
    - 'microwave': Horno de Microondas (2450 - 2475 MHz broad noisy emissions)
    - 'bluetooth': Bluetooth FHSS (Spikes across 2402 - 2480 MHz)
    - 'video_cam': Cámara Inalámbrica Analógica (Broad continuous FM at 2414 MHz)
    - 'radar_5g': Radar Pulses 5 GHz (Sharp pulse at 5600 MHz)

    Returns:
    - (curve_dbm, label, center_freq_mhz, color_hex)
    """
    p_floor_lin = 10.0 ** (noise_floor_dbm / 10.0)
    total_lin = np.full_like(freq_axis, p_floor_lin)

    if interferer_type == "microwave":
        # Broad noisy spectrum around 2455 MHz covering channels 8-11
        f_c = 2455.0
        bw = 35.0
        peak_dbm = -42.0
        sigma = bw / 2.0
        # Add random noise ripple to simulate magnetron duty cycle fluctuation
        noise_ripple = np.random.uniform(-3.0, 3.0, size=freq_axis.shape)
        p_peak_lin = 10.0 ** ((peak_dbm + noise_ripple) / 10.0)
        shape = np.exp(-((freq_axis - f_c) ** 2) / (2.0 * sigma**2))
        total_lin += p_peak_lin * shape
        return 10.0 * np.log10(total_lin), "⚠️ [NO-WIFI] Horno Microondas (2.45 GHz)", f_c, "#ff3300"

    elif interferer_type == "bluetooth":
        # Bluetooth FHSS: Generate 5-8 random 1 MHz hopping spikes across 2.4 GHz
        f_c = 2440.0
        for _ in range(7):
            hop_f = np.random.uniform(2402.0, 2480.0)
            peak_dbm = np.random.uniform(-65.0, -50.0)
            p_peak_lin = 10.0 ** (peak_dbm / 10.0)
            shape = np.exp(-((freq_axis - hop_f) ** 2) / (2.0 * 0.8**2))
            total_lin += p_peak_lin * shape
        return 10.0 * np.log10(total_lin), "⚠️ [NO-WIFI] Bluetooth FHSS (Hopping)", f_c, "#ff9900"

    elif interferer_type == "video_cam":
        # Analog 2.4 GHz Video Sender FM signal around 2414 MHz
        f_c = 2414.0
        bw = 18.0
        peak_dbm = -48.0
        sigma = bw / 3.0
        p_peak_lin = 10.0 ** (peak_dbm / 10.0)
        shape = np.exp(-((freq_axis - f_c) ** 4) / (2.0 * sigma**4))  # Flatter top
        total_lin += p_peak_lin * shape
        return 10.0 * np.log10(total_lin), "⚠️ [NO-WIFI] Cámara Inalámbrica FM", f_c, "#ff00cc"

    elif interferer_type == "radar_5g":
        # Weather / DFS Radar pulse at 5600 MHz
        f_c = 5600.0
        bw = 8.0
        peak_dbm = -35.0
        sigma = bw / 4.0
        p_peak_lin = 10.0 ** (peak_dbm / 10.0)
        shape = np.exp(-((freq_axis - f_c) ** 2) / (2.0 * sigma**2))
        total_lin += p_peak_lin * shape
        return 10.0 * np.log10(total_lin), "⚠️ [NO-WIFI] Radar DFS (5.6 GHz)", f_c, "#ff0033"

    # Default empty floor
    return np.full_like(freq_axis, noise_floor_dbm), "", 2412.0, "#ffffff"



def compute_cumulative_spectrum(
    curves_dbm: List[np.ndarray],
    noise_floor_dbm: float = DEFAULT_NOISE_FLOOR_DBM,
) -> np.ndarray:
    """
    Sums multiple RF signal curves in the linear power domain (mW)
    and converts back to logarithmic dBm.
    """
    if not curves_dbm:
        return np.full(1, noise_floor_dbm)

    p_floor_lin = 10.0 ** (noise_floor_dbm / 10.0)
    total_lin = np.full_like(curves_dbm[0], p_floor_lin)

    for curve in curves_dbm:
        curve_lin = 10.0 ** (curve / 10.0)
        total_lin += np.maximum(0.0, curve_lin - p_floor_lin)

    cumulative_dbm = 10.0 * np.log10(total_lin)
    return np.clip(cumulative_dbm, noise_floor_dbm, 0.0)


def analyze_channel_congestion(
    ap_list: List[Dict],
    band: str = "2.4GHz",
) -> List[Dict]:
    """
    Analyzes list of APs and calculates congestion metrics per channel.

    Returns a list of dicts with:
    - channel: int
    - freq_mhz: int
    - ap_count: int
    - max_rssi_dbm: float
    - total_energy_score: float
    - recommendation: str ("Excelente", "Bueno", "Congestionado", "Saturado")
    """
    target_channels = (
        list(CHANNELS_2_4GHZ.keys()) if band == "2.4GHz" else RECOMMENDED_5GHZ_CHANNELS
    )

    results = []
    for ch in target_channels:
        center_f = channel_to_freq(ch, band)
        # Find APs on or overlapping this channel
        count = 0
        max_rssi = DEFAULT_NOISE_FLOOR_DBM
        total_lin = 0.0

        for ap in ap_list:
            ap_ch = ap.get("channel", 1)
            ap_f = ap.get("freq_mhz", channel_to_freq(ap_ch))
            ap_rssi = ap.get("rssi", DEFAULT_NOISE_FLOOR_DBM)

            # Check overlap within 22 MHz range
            if abs(ap_f - center_f) <= 15:
                count += 1
                if ap_rssi > max_rssi:
                    max_rssi = ap_rssi
                total_lin += 10.0 ** (ap_rssi / 10.0)

        # Rating logic
        if count == 0:
            rating = "Excelente (Limpio)"
            score = 0.0
        elif count == 1 and max_rssi < -75:
            rating = "Bueno (Poca Interferencia)"
            score = 1.0
        elif count <= 3 and max_rssi < -65:
            rating = "Moderado"
            score = 2.5
        else:
            rating = "Congestionado"
            score = 4.0 + count

        results.append({
            "channel": ch,
            "freq_mhz": center_f,
            "ap_count": count,
            "max_rssi_dbm": max_rssi if count > 0 else DEFAULT_NOISE_FLOOR_DBM,
            "total_energy_score": score,
            "rating": rating,
        })

    # Sort by lowest congestion score
    results.sort(key=lambda x: (x["total_energy_score"], x["ap_count"], -x["max_rssi_dbm"]))
    return results
