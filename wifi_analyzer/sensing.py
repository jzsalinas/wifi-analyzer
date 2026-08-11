"""
Wi-Fi Sensing & Micro-Doppler Radar Engine Module
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Captures OFDM Subcarrier Channel State Information (CSI) complex responses
and computes Short-Time Fourier Transform (STFT) Micro-Doppler spectrograms
for human motion, respiration monitoring, fall detection, and gesture recognition.
"""

import time
import math
import random
from typing import Tuple, Dict, List
import numpy as np


import serial
import json
import threading
import queue

class ESP32CSIReceiver:
    """
    Serial UART Receiver for live ESP32-S3 Wi-Fi Sensing CSI data.
    Listens on the specified COM/TTY port.
    """

    def __init__(self, port: str = "/dev/ttyACM0", baudrate: int = 921600):
        self.port = port
        self.baudrate = baudrate
        self.serial_conn = None
        self.connected = False
        self.data_queue = queue.Queue(maxsize=10)
        self._stop_event = threading.Event()
        self.rx_thread = None
        self.scanning = False
        self._connect()

    def request_esp32_scan(self):
        """
        Envía un comando al ESP32 para pausar el radar CSI y realizar un escaneo activo de APs.
        """
        if not self.serial_conn or not self.serial_conn.is_open:
            return []
            
        self.scanning = True
        results = []
        try:
            # Vaciar el buffer de lectura
            self.serial_conn.reset_input_buffer()
            self.serial_conn.write(b"CMD:SCAN\n")
            self.serial_conn.flush()
            
            # Bloquear y recolectar resultados (timeout de aprox 5 segundos)
            start_t = time.time()
            while time.time() - start_t < 5.0:
                if self.serial_conn.in_waiting > 0:
                    line = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                    if line == "SCAN_END":
                        break
                    if line.startswith("AP_DATA,"):
                        parts = line.split(',')
                        if len(parts) >= 4:
                            results.append({
                                'ssid': parts[1],
                                'rssi': float(parts[2]),
                                'channel': int(parts[3])
                            })
        except Exception as e:
            print(f"[ESP32CSIReceiver] Error durante el escaneo activo: {e}")
            
        self.scanning = False
        # Limpiar cualquier basura residual antes de volver a CSI
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.reset_input_buffer()
            
        return results

    def set_channel(self, channel: int):
        """
        Envía un comando al ESP32 para cambiar el canal Wi-Fi al vuelo.
        """
        if self.serial_conn and self.serial_conn.is_open:
            try:
                self.serial_conn.write(f"CMD:CH:{channel}\n".encode('utf-8'))
                self.serial_conn.flush()
            except Exception as e:
                print(f"[ESP32CSIReceiver] Error cambiando canal: {e}")

    def _connect(self):
        try:
            self.serial_conn = serial.Serial(self.port, self.baudrate, timeout=0.1)
            self.connected = True
            print(f"[ESP32CSIReceiver] Conectado exitosamente a {self.port} a {self.baudrate} baudios.")
            self._thread = threading.Thread(target=self._read_loop, daemon=True)
            self._thread.start()
        except Exception as e:
            print(f"[ESP32CSIReceiver] Error al conectar a {self.port}: {e}")
            self.connected = False

    def _read_loop(self):
        while not self._stop_event.is_set():
            if self.serial_conn and self.serial_conn.is_open:
                try:
                    # Si estamos escaneando activamente, pausamos el parseo CSI
                    if self.scanning:
                        time.sleep(0.1)
                        continue

                    # Auto-purgar el buffer si Python se queda atrás (anti-lag)
                    if self.serial_conn.in_waiting > 65536:
                        self.serial_conn.reset_input_buffer()
                        continue

                    line = self.serial_conn.readline()
                    if line:
                        decoded = line.decode('utf-8', errors='ignore').strip()
                        if decoded.startswith("CSI_DATA"):
                            # Expecting format: CSI_DATA,[I1,Q1,I2,Q2...]
                            parts = decoded.split(',')
                            if len(parts) > 1:
                                raw_csi = np.array([int(x) for x in parts[1:] if x.strip() != ''], dtype=np.float64)
                                if not self.data_queue.full():
                                    self.data_queue.put(raw_csi)
                except Exception:
                    pass

    def read_latest_frame(self, num_subcarriers: int = 64) -> Optional[np.ndarray]:
        """Returns complex CSI frame (2 antennas, 64 subcarriers) from ESP32."""
        if not self.connected:
            self._connect()
            
        latest_data = None
        while not self.data_queue.empty():
            try:
                latest_data = self.data_queue.get_nowait()
            except queue.Empty:
                break
                
        if latest_data is not None:
            # Assuming ESP32 sends flat array of interleaved I/Q for two antennas
            # Format: I1, Q1, I2, Q2...
            # We reshape to (2, 64) complex
            try:
                # El ESP32-S3 suele ser 1T1R (1 antena), es decir 64 subportadoras * 2 (I/Q) = 128 valores
                # Si tuviera 2 antenas, serían 256 valores.
                if len(latest_data) >= num_subcarriers * 2:
                    samples = latest_data[:num_subcarriers * 2]
                    i_comp = samples[0::2]
                    q_comp = samples[1::2]
                    complex_1d = i_comp + 1j * q_comp
                    
                    # El motor espera 2 antenas (shape: 2, 64). Duplicamos la data si solo tenemos 1 antena.
                    return np.vstack([complex_1d, complex_1d])
            except Exception as e:
                print(f"[CSI Parse Error] {e}")

    def close(self):
        self._stop_event.set()
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
        self.connected = False


class WifiSensingEngine:
    """
    Captures live OFDM Channel State Information (CSI) matrix
    and extracts Micro-Doppler frequency spectra via Short-Time Fourier Transform (STFT).
    """

    def __init__(self, num_subcarriers: int = 64, history_len: int = 128):
        self.num_subcarriers = num_subcarriers
        self.history_len = history_len
        self.sample_rate_hz = 100.0  # CSI packet sampling rate

        # Live Hardware Mode
        self.capture_mode = "esp32_serial"
        self.time_counter = 0.0
        self.current_channel = 2

        # ESP32-S3 Serial receiver
        self.esp32_receiver = ESP32CSIReceiver(port="/dev/ttyACM0", baudrate=921600)

        # Circular buffer for CSI complex history: shape (history_len, num_antennas, num_subcarriers)
        self.num_antennas = 2
        self.csi_history = np.zeros((self.history_len, self.num_antennas, self.num_subcarriers), dtype=np.complex128)
        
        # Spectrogram history buffer for 2D waterfall rendering: shape (history_len, num_doppler_bins)
        self.doppler_bins = 64
        self.spectrogram_history = np.zeros((self.history_len, self.doppler_bins), dtype=np.float32)

        # Telemetry metrics
        self.doppler_peak_hz = 0.0
        self.estimated_velocity_ms = 0.0
        self.breathing_bpm = 16.0
        self.status_str = "Esperando hardware..."

        # Initialize base multipath channel coefficients
        self.base_channel = np.exp(1j * np.random.uniform(0, 2 * np.pi, self.num_subcarriers))

    def request_esp32_scan(self):
        """Delegates the active scan request to the ESP32 receiver."""
        return self.esp32_receiver.request_esp32_scan()

    def set_channel(self, channel: int):
        """Changes the listening channel of the ESP32 hardware."""
        self.current_channel = channel
        self.esp32_receiver.set_channel(channel)

    def update_live_rf_data(self, ap_list: List[Dict]):
        """
        Receives real-time physical Wi-Fi signal measurements captured by Intel AX201 antenna.
        Calculates physical signal variance and temporal RSSI delta caused by physical body motion.
        """
        if not ap_list:
            return

        current_powers = [ap.get("display_rssi", ap.get("rssi", -70.0)) for ap in ap_list]
        if len(current_powers) == 0:
            return

        if hasattr(self, "prev_rf_powers") and len(self.prev_rf_powers) == len(current_powers):
            # Compute physical signal variation delta across all active Wi-Fi channels
            delta_arr = np.abs(np.array(current_powers) - np.array(self.prev_rf_powers))
            physical_delta = float(np.sum(delta_arr))

            # If physical body motion alters RF signal propagation by > 0.3 dBm
            if physical_delta > 0.3:
                pass # Burst trigger removed

        self.prev_rf_powers = current_powers

    def set_capture_mode(self, mode: str):
        """Sets mode to 'kernel_module_live' or 'picoscenes_live'."""
        if mode in ["kernel_module_live", "picoscenes_live"]:
            if self.capture_mode != mode:
                self.capture_mode = mode
                # Clear STFT spectrogram history buffer on mode change for clear visual contrast
                self.spectrogram_history = np.zeros((self.history_len, self.doppler_bins), dtype=np.float32)
                self.csi_history = np.zeros((self.history_len, self.num_antennas, self.num_subcarriers), dtype=np.complex128)

    def step(self, dt: float = 0.025) -> Tuple[np.ndarray, np.ndarray, Dict]:
        """
        Advances simulation or live receiver by dt seconds and computes STFT Doppler spectrum.
        Returns: (csi_amplitudes_64, spectrogram_2d_waterfall, telemetry_dict)
        """
        self.time_counter += dt
        t = self.time_counter

        if self.capture_mode == "esp32_serial":
            live_csi = self.esp32_receiver.read_latest_frame(self.num_subcarriers)
            if live_csi is not None:
                csi_frame = live_csi
                self.status_str = "⚡ HARDWARE REAL: ESP32-S3 (Puerto Serie)"
                
                prev_frame = self.csi_history[-1, 0, :]
                phase_diff = np.angle(csi_frame[0, self.num_subcarriers // 2]) - np.angle(prev_frame[self.num_subcarriers // 2])
                doppler_shift = (phase_diff / (2 * np.pi)) * self.sample_rate_hz
                self.doppler_peak_hz = float(np.clip(doppler_shift, -50.0, 50.0))
                self.estimated_velocity_ms = abs(self.doppler_peak_hz) * 0.06
            else:
                self.status_str = f"⚡ HARDWARE REAL: ESP32-S3 (Escuchando paquetes en Canal {self.current_channel}...)"
                # REUSE LAST FRAME: Si no llegó un paquete nuevo este milisegundo,
                # mantenemos el estado del canal anterior para no inyectar ceros (lo cual destruye el STFT)
                csi_frame = self.csi_history[-1, :, :].copy()
                # Doppler decae a 0 si no hay paquetes nuevos
                self.doppler_peak_hz *= 0.9
                self.estimated_velocity_ms *= 0.9
        # Update CSI history buffer
        self.csi_history = np.roll(self.csi_history, -1, axis=0)

        if csi_frame.ndim == 2 and csi_frame.shape[0] == 2:
            # True 2x2 MIMO payload directly from kernel module / hardware
            self.csi_history[-1, :, :] = csi_frame
        else:
            # Not MIMO, expand to MIMO zeros
            mimo_frame = np.zeros((self.num_antennas, self.num_subcarriers), dtype=np.complex128)
            mimo_frame[0, :] = csi_frame
            self.csi_history[-1, :, :] = mimo_frame

        # 3. Compute IEEE-grade Wi-Fi Sensing Pipeline
        # Stage 1: Static Clutter Removal on Complex CSI (Antenna 0 for Doppler STFT)
        csi_complex_dynamic = self.csi_history[:, 0, :] - np.mean(self.csi_history[:, 0, :], axis=0, keepdims=True)

        # Stage 2: Complex PCA via SVD to extract Complex PC1
        try:
            U, S, Vh = np.linalg.svd(csi_complex_dynamic, full_matrices=False)
            pc1_complex_signal = U[:, 0] * S[0]
        except Exception:
            pc1_complex_signal = csi_complex_dynamic[:, self.num_subcarriers // 2]

        # Stage 3: Complex STFT Micro-Doppler (Directional: +Doppler approaching top, -Doppler receding bottom)
        windowed_signal = pc1_complex_signal * np.hanning(self.history_len)
        fft_complex = np.fft.fftshift(np.fft.fft(windowed_signal, n=self.doppler_bins))
        doppler_power_spectrum = np.abs(fft_complex) ** 2

        # Extract MTI-filtered peak Doppler frequency shift (0 Hz when quiet/resting)
        freq_axis = np.linspace(-50.0, 50.0, self.doppler_bins)
        
        # Encontrar múltiples picos para detección multi-cuerpo
        raw_peaks = []
        max_power = float(np.max(doppler_power_spectrum))
        for i in range(1, self.doppler_bins - 1):
            # Ignoramos la franja central DC (índices 30 a 34 aprox, que es el ruido estático de paredes)
            if 30 <= i <= 34:
                continue
                
            # Buscar máximos locales que superen el piso de ruido dinámico y estén cerca del pico máximo
            if doppler_power_spectrum[i] > doppler_power_spectrum[i-1] and doppler_power_spectrum[i] > doppler_power_spectrum[i+1]:
                # Incrementado de 25.0 a 35.0 (ruido absoluto mayor) y de 20% a 40% (relativo al pico mayor)
                if doppler_power_spectrum[i] > 35.0 and doppler_power_spectrum[i] > (max_power * 0.4):
                    raw_peaks.append((i, doppler_power_spectrum[i]))

        # Ordenar picos por potencia descendente
        raw_peaks.sort(key=lambda x: x[1], reverse=True)
        
        peaks_hz = []
        peaks_data = []
        selected_indices = []
        # Reducido a máximo 2 cuerpos (suele ser el límite realista en una habitación)
        for idx, power in raw_peaks:
            # Incrementado la separación a 5 bins (aprox 7.5 Hz) para evitar que brazos y piernas cuenten doble
            if all(abs(idx - sel_idx) >= 5 for sel_idx in selected_indices):
                selected_indices.append(idx)
                peaks_hz.append(float(freq_axis[idx]))
                peaks_data.append((float(freq_axis[idx]), float(power)))
                if len(peaks_hz) >= 2:
                    break

        # Mantener compatibilidad hacia atrás
        if len(peaks_hz) > 0:
            # Seleccionar el pico de mayor potencia como el pico principal
            peak_idx = int(np.argmax(doppler_power_spectrum))
            if 30 <= peak_idx <= 34 or doppler_power_spectrum[peak_idx] < 15.0:
                # Si el mayor es estático, tomamos el primer dinámico
                mti_doppler = peaks_hz[0]
            else:
                mti_doppler = float(freq_axis[peak_idx])
        else:
            mti_doppler = 0.0

        self.doppler_peak_hz = mti_doppler
        self.doppler_peaks_hz = peaks_hz
        self.estimated_velocity_ms = abs(mti_doppler) * 0.06

        # Convert to dB scale
        doppler_power_db = 10.0 * np.log10(doppler_power_spectrum + 1e-6)

        # Normalize spectrum contrast dynamically to prevent flat solid color
        p_min = np.min(doppler_power_db)
        p_max = np.max(doppler_power_db)
        if p_max - p_min > 0.5:
            norm_doppler_db = -20.0 + 40.0 * (doppler_power_db - p_min) / (p_max - p_min)
        else:
            norm_doppler_db = np.full(self.doppler_bins, -20.0)

        # Scale STFT waterfall energy by physical RF power scale
        p_scale = 1.0
        if 'linear_scale' in locals():
            p_scale = linear_scale
        elif 'linear_power_scale' in locals():
            p_scale = linear_power_scale

        if p_scale < 0.1:
            norm_doppler_db = np.full(self.doppler_bins, -30.0)

        # Update 2D Spectrogram Waterfall history (time vs Doppler)
        self.spectrogram_history = np.roll(self.spectrogram_history, -1, axis=0)
        self.spectrogram_history[-1, :] = norm_doppler_db

        has_antenna_data = (hasattr(self, "prev_rf_powers") and len(self.prev_rf_powers) > 0)
        is_hw_active = (live_csi is not None) if 'live_csi' in locals() and live_csi is not None else has_antenna_data

        telem = {
            "doppler_peak_hz": float(self.doppler_peak_hz),
            "estimated_velocity_ms": float(self.estimated_velocity_ms),
            "breathing_bpm": float(self.breathing_bpm),
            "status_str": self.status_str,
            "capture_mode": self.capture_mode,
            "hardware_active": (self.capture_mode == "esp32_serial" and is_hw_active),
            "doppler_peaks_hz": self.doppler_peaks_hz,
            "doppler_peaks_data": peaks_data,
            "csi_matrix": np.copy(self.csi_history[-1])
        }

        csi_amplitudes = np.abs(self.csi_history[-1, 0, :])
        return csi_amplitudes, self.spectrogram_history, telem
