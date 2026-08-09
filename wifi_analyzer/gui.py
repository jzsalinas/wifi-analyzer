"""
GUI & Visualizer Module (PyQt6 + PyQtGraph)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Implements the main desktop window, real-time dark spectrum analyzer widget,
control panels, AP table view, and RF channel recommendation engine.
"""

import random
from typing import List, Dict, Optional
import numpy as np

from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QColor, QFont, QPen, QBrush, QIcon, QCursor
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QSplitter, QGroupBox, QFrame, QLineEdit, QTabWidget, QMessageBox,
    QToolTip
)
import pyqtgraph as pg

from wifi_analyzer.rf_math import (
    generate_gaussian_curve, generate_ofdm_mask_curve, compute_cumulative_spectrum,
    generate_non_wifi_interferer_curve, analyze_channel_congestion, channel_to_freq, freq_to_channel,
    CHANNELS_2_4GHZ, RECOMMENDED_5GHZ_CHANNELS, DEFAULT_NOISE_FLOOR_DBM
)
from wifi_analyzer.scanner import ScanWorker, convert_dbm_to_percent, LinuxIntelSpectralScanner
from wifi_analyzer.sensing import WifiSensingEngine

# Configure PyQtGraph global options for dark theme & OpenGL GPU acceleration
pg.setConfigOption("background", "#090b10")
pg.setConfigOption("foreground", "#d0d4e4")
pg.setConfigOption("useOpenGL", True)
pg.setConfigOption("enableExperimental", True)
pg.setConfigOptions(antialias=True)


class SpectrumAnalyzerWindow(QMainWindow):
    """Main Application Window for Wi-Fi Spectrum Analyzer Simulator."""

    def __init__(self, force_simulated: bool = False, scan_interval: float = 3.0):
        super().__init__()
        self.setWindowTitle("Analizador de Espectro Wi-Fi Simulado & Radar Pasivo CSI v1.0")
        self.resize(1280, 850)
        self.setMinimumSize(960, 640)

        self.current_band = "2.4GHz"  # "2.4GHz", "5GHz", "Dual"
        self.curve_mode = "gaussian"  # "gaussian", "ofdm"
        self.show_fill = True
        self.show_cumulative = True
        self.show_channel_markers = True
        self.show_peak_hold = False

        self.ap_data_list: List[Dict] = []
        self.curve_items: List[Dict] = []  # Stores pyqtgraph PlotDataItem references
        self.cumulative_item = None
        self.peak_hold_item = None
        self.peak_hold_data = None
        self.fft_plot_item = None
        self.fft_hud_badge = None
        self.selected_ap_bssid: Optional[str] = None
        self.disabled_bssids: set = set()

        # Wi-Fi Sensing & Radar Pasivo State
        self.sensing_engine = WifiSensingEngine()
        self.sensing_active = True

        # Setup UI layout and styling
        self._apply_theme()
        self._init_ui()

        # Scanner thread setup
        self.worker = ScanWorker(interval_sec=scan_interval, simulated=force_simulated)
        self.worker.scan_completed.connect(self._on_scan_completed)
        self.worker.fft_completed.connect(self._on_fft_completed)
        self.worker.scan_error.connect(self._on_scan_error)
        self.worker.start()

        # 50 FPS Animation Timer for smooth signal gliding & RF breathing
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(25)  # 40 Hz / 25 ms
        self.anim_timer.timeout.connect(self._on_animation_tick)
        self.anim_timer.start()

        # Update UI switch state
        self.simulated_checkbox.setChecked(self.worker.simulated)

    def _apply_theme(self):
        """Applies a sleek, dark oscilloscope/spectrum analyzer Qt stylesheet."""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #0d0f18;
            }
            QWidget {
                color: #e0e4f0;
                font-family: 'Segoe UI', 'Roboto', 'Inter', sans-serif;
                font-size: 13px;
            }
            QGroupBox {
                background-color: #131722;
                border: 1px solid #232838;
                border-radius: 8px;
                margin-top: 12px;
                font-weight: bold;
                color: #00e5ff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 5px;
            }
            QPushButton {
                background-color: #1c2234;
                color: #ffffff;
                border: 1px solid #2e3650;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #28314a;
                border-color: #00e5ff;
                color: #00e5ff;
            }
            QPushButton:pressed {
                background-color: #00e5ff;
                color: #090b10;
            }
            QPushButton#scan_now_btn {
                background-color: #00b894;
                color: #ffffff;
                border: none;
            }
            QPushButton#scan_now_btn:hover {
                background-color: #00cec9;
            }
            QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
                background-color: #171c2b;
                border: 1px solid #2a324a;
                border-radius: 6px;
                padding: 5px 10px;
                color: #00ffea;
            }
            QComboBox::drop-down {
                border: none;
            }
            QCheckBox {
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid #3a4668;
                background-color: #171c2b;
            }
            QCheckBox::indicator:checked {
                background-color: #00e5ff;
                border-color: #00e5ff;
            }
            QTableWidget {
                background-color: #111420;
                gridline-color: #1f2536;
                border: 1px solid #202638;
                border-radius: 6px;
                selection-background-color: #253350;
                selection-color: #00e5ff;
            }
            QHeaderView::section {
                background-color: #171c2b;
                color: #8a96b8;
                padding: 6px;
                border: none;
                border-bottom: 2px solid #00e5ff;
                font-weight: bold;
            }
            QStatusBar {
                background-color: #0a0c13;
                color: #7280a3;
                border-top: 1px solid #1a2030;
            }
            QTabWidget::pane {
                border: 1px solid #232838;
                background-color: #131722;
                border-radius: 8px;
            }
            QTabBar::tab {
                background-color: #131724;
                color: #a0a8c0;
                padding: 8px 18px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: bold;
            }
            QTabBar::tab:selected {
                background-color: #1c2234;
                color: #00e5ff;
                border-bottom: 2px solid #00e5ff;
            }
            QTabWidget::pane {
                border: 1px solid #232838;
                background-color: #090b10;
                border-radius: 6px;
            }
        """)

    def _init_ui(self):
        """Initializes main UI layout with top-level tabs for Spectrum Analyzer and Wi-Fi Sensing Radar."""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)

        # Main Top-Level Tab Widget
        self.main_tabs = QTabWidget()

        # --- Tab 1: 📡 Analizador de Espectro RF ---
        tab1_widget = QWidget()
        tab1_layout = QVBoxLayout(tab1_widget)
        tab1_layout.setContentsMargins(4, 4, 4, 4)

        control_bar = self._create_control_bar()
        tab1_layout.addWidget(control_bar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        plot_container = self._create_spectrum_plot_container()
        splitter.addWidget(plot_container)

        bottom_tabs = QTabWidget()
        bottom_tabs.addTab(self._create_ap_table_tab(), "📡 Lista de Redes Wi-Fi (APs)")
        bottom_tabs.addTab(self._create_congestion_tab(), "📊 Análisis de Congestión & Canales Recomendados")
        splitter.addWidget(bottom_tabs)
        splitter.setSizes([500, 300])

        tab1_layout.addWidget(splitter)
        self.main_tabs.addTab(tab1_widget, "📡 Espectro RF (Site Survey)")

        # --- Tab 2: 🦇 Wi-Fi Sensing & Radar Pasivo ---
        tab2_widget = self._create_wifi_sensing_tab()
        self.main_tabs.addTab(tab2_widget, "🦇 Wi-Fi Sensing & Radar Pasivo (Micro-Doppler)")

        main_layout.addWidget(self.main_tabs)
        self.statusBar().showMessage("Inicializando escáner de espectro y motor de radar Wi-Fi Sensing...")

    def _create_control_bar(self) -> QWidget:
        container = QFrame()
        container.setStyleSheet("QFrame { background-color: #13172a; border-radius: 8px; border: 1px solid #232a40; }")
        main_ctrl_layout = QVBoxLayout(container)
        main_ctrl_layout.setContentsMargins(12, 8, 12, 8)
        main_ctrl_layout.setSpacing(8)

        # Row 1: Title, Band, Model, and Visualization Toggles
        row1_layout = QHBoxLayout()
        row1_layout.setSpacing(12)

        title_label = QLabel("📻 SpectrumAnalyzer RF")
        title_label.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        title_label.setStyleSheet("color: #00e5ff;")
        row1_layout.addWidget(title_label)

        row1_layout.addWidget(QLabel("Banda:"))
        self.band_combo = QComboBox()
        self.band_combo.addItems(["2.4 GHz", "5 GHz", "Todas (Dual)"])
        self.band_combo.currentIndexChanged.connect(self._on_band_changed)
        row1_layout.addWidget(self.band_combo)

        row1_layout.addWidget(QLabel("Modelo RF:"))
        self.model_combo = QComboBox()
        self.model_combo.addItems(["Campana Gaussiana", "Máscara OFDM Flat-top"])
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        row1_layout.addWidget(self.model_combo)

        self.fill_checkbox = QCheckBox("Relleno Neón")
        self.fill_checkbox.setChecked(True)
        self.fill_checkbox.toggled.connect(self._on_toggles_changed)
        row1_layout.addWidget(self.fill_checkbox)

        self.cumul_checkbox = QCheckBox("Envolvente Acumulada")
        self.cumul_checkbox.setChecked(True)
        self.cumul_checkbox.toggled.connect(self._on_toggles_changed)
        row1_layout.addWidget(self.cumul_checkbox)

        self.peak_checkbox = QCheckBox("Peak Hold")
        self.peak_checkbox.setChecked(False)
        self.peak_checkbox.toggled.connect(self._on_toggles_changed)
        row1_layout.addWidget(self.peak_checkbox)

        self.simulated_checkbox = QCheckBox("Modo Demo / Simulado")
        self.simulated_checkbox.setToolTip("Activa generador de redes sintéticas para pruebas sin tarjeta Wi-Fi o en VM")
        self.simulated_checkbox.toggled.connect(self._on_simulated_toggled)
        row1_layout.addWidget(self.simulated_checkbox)

        row1_layout.addStretch()
        main_ctrl_layout.addLayout(row1_layout)

        # Row 2: Non-WiFi Interference, Scan Interval, Intel FFT Toggle, and Scan Now Button
        row2_layout = QHBoxLayout()
        row2_layout.setSpacing(12)

        row2_layout.addWidget(QLabel("Interferencia No-WiFi:"))
        self.non_wifi_combo = QComboBox()
        self.non_wifi_combo.addItems([
            "Ninguna",
            "Horno Microondas (2.45 GHz)",
            "Bluetooth FHSS (Hopping)",
            "Cámara Inalámbrica FM",
            "Radar DFS (5.6 GHz)"
        ])
        self.non_wifi_combo.setToolTip("Simula señales interferentes que no usan protocolo Wi-Fi pero ocupan el espectro ISM")
        self.non_wifi_combo.currentIndexChanged.connect(self._on_toggles_changed)
        row2_layout.addWidget(self.non_wifi_combo)

        row2_layout.addWidget(QLabel("Intervalo:"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.1, 10.0)
        self.interval_spin.setSingleStep(0.1)
        self.interval_spin.setDecimals(1)
        self.interval_spin.setSuffix(" s")
        self.interval_spin.setValue(1.0)
        self.interval_spin.valueChanged.connect(self._on_interval_changed)
        row2_layout.addWidget(self.interval_spin)

        row2_layout.addStretch()

        self.intel_btn = QPushButton("⚡ Intel FFT (Hardware)")
        self.intel_btn.setCheckable(True)
        self.intel_btn.setToolTip("Activa/desactiva la captura espectral por hardware de tu tarjeta Intel AX201")
        self.intel_btn.clicked.connect(self._on_intel_fft_clicked)
        row2_layout.addWidget(self.intel_btn)

        self.scan_btn = QPushButton("Escanear Ahora")
        self.scan_btn.setObjectName("scan_now_btn")
        self.scan_btn.clicked.connect(self._trigger_immediate_scan)
        row2_layout.addWidget(self.scan_btn)

        main_ctrl_layout.addLayout(row2_layout)
        return container

    def _create_spectrum_plot_container(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        # PyQtGraph PlotWidget
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setTitle("Ocupación de Espectro Wi-Fi (Potencia RSSI vs Frecuencia)", color="#00e5ff", size="12pt")
        self.plot_widget.setLabel("left", "Potencia RSSI", units="dBm")
        self.plot_widget.setLabel("bottom", "Frecuencia Central", units="MHz")
        self.plot_widget.showGrid(x=True, y=True, alpha=0.25)
        self.plot_widget.setYRange(-100, -20, padding=0.02)

        # Add top axis for Wi-Fi Channel Numbers
        self.plot_item = self.plot_widget.getPlotItem()
        self.top_axis = pg.AxisItem("top")
        self.plot_item.setAxisItems({"top": self.top_axis})
        self.top_axis.setLabel("Canal Wi-Fi")
        self.top_axis.setStyle(showValues=True)

        # Crosshair cursor for inspect tooltip
        self.v_line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen("#00e5ff", width=1, style=Qt.PenStyle.DashLine))
        self.h_line = pg.InfiniteLine(angle=0, movable=False, pen=pg.mkPen("#00e5ff", width=1, style=Qt.PenStyle.DashLine))
        self.plot_widget.addItem(self.v_line, ignoreBounds=True)
        self.plot_widget.addItem(self.h_line, ignoreBounds=True)

        # HUD Label inside plot for crosshair coords
        self.hud_label = pg.TextItem(text="", color="#00e5ff", anchor=(0, 1))
        self.hud_label.setFont(QFont("Consolas", 10))
        self.plot_widget.addItem(self.hud_label)

        # Signal for mouse movement hovering over spectrum plot
        self.plot_widget.scene().sigMouseMoved.connect(self._on_mouse_moved)

        layout.addWidget(self.plot_widget)
        self._update_plot_axis_limits()
        return container

    def _create_ap_table_tab(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)

        # Top filter search bar and batch action buttons
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("Filtrar por SSID / MAC:"))
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Escribe para buscar red...")
        self.filter_input.textChanged.connect(self._apply_table_filter)
        filter_layout.addWidget(self.filter_input)

        filter_layout.addSpacing(15)

        # Batch curve visibility buttons
        self.show_all_btn = QPushButton("☑ Mostrar Todas")
        self.show_all_btn.setToolTip("Activa las curvas de todas las redes")
        self.show_all_btn.clicked.connect(self._show_all_aps)
        filter_layout.addWidget(self.show_all_btn)

        self.hide_all_btn = QPushButton("☐ Ocultar Todas")
        self.hide_all_btn.setToolTip("Desactiva las curvas de todas las redes")
        self.hide_all_btn.clicked.connect(self._hide_all_aps)
        filter_layout.addWidget(self.hide_all_btn)

        self.isolate_btn = QPushButton("🎯 Aislar Seleccionada")
        self.isolate_btn.setToolTip("Oculta todas las redes excepto la seleccionada actualmente")
        self.isolate_btn.clicked.connect(self._isolate_selected_ap)
        filter_layout.addWidget(self.isolate_btn)

        filter_layout.addStretch()

        self.ap_count_label = QLabel("Redes detectadas: 0")
        self.ap_count_label.setStyleSheet("color: #00ff88; font-weight: bold;")
        filter_layout.addWidget(self.ap_count_label)
        layout.addLayout(filter_layout)

        # Table Widget
        self.table = QTableWidget()
        self.table.setColumnCount(10)
        self.table.setHorizontalHeaderLabels([
            "Ver", "SSID", "BSSID (MAC)", "Signal (dBm)", "Potencia (%)",
            "Canal", "Frecuencia", "Ancho (BW)", "Seguridad", "Banda"
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._on_table_row_selected)
        self.table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.table)

        return container

    def _create_congestion_tab(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)

        # Channel Recommendation Box
        recommend_group = QGroupBox("💡 Diagnóstico & Recomendación de Canales Limpios")
        rec_layout = QVBoxLayout(recommend_group)
        self.recommend_label_24 = QLabel("Analizando espectro 2.4 GHz...")
        self.recommend_label_24.setStyleSheet("font-size: 14px; font-weight: bold; color: #00ff88;")
        rec_layout.addWidget(self.recommend_label_24)

        self.recommend_label_5 = QLabel("Analizando espectro 5 GHz...")
        self.recommend_label_5.setStyleSheet("font-size: 14px; font-weight: bold; color: #00e5ff;")
        rec_layout.addWidget(self.recommend_label_5)

        layout.addWidget(recommend_group)

        # Detailed Congestion Table
        self.congestion_table = QTableWidget()
        self.congestion_table.setColumnCount(6)
        self.congestion_table.setHorizontalHeaderLabels([
            "Canal", "Frecuencia (MHz)", "Redes en Canal", "Máx Potencia (dBm)",
            "Puntaje Interferencia", "Estado de Congestión"
        ])
        self.congestion_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.congestion_table)

        return container

    def _update_plot_axis_limits(self):
        """Sets X-axis frequency range and channel ticks according to current band."""
        self.plot_widget.clear()
        # Re-add lines and HUD
        self.plot_widget.addItem(self.v_line, ignoreBounds=True)
        self.plot_widget.addItem(self.h_line, ignoreBounds=True)
        self.plot_widget.addItem(self.hud_label)

        self.curve_items.clear()
        self.cumulative_item = None
        self.peak_hold_item = None
        self.peak_hold_data = None

        if self.current_band == "2.4GHz":
            min_f, max_f = 2390.0, 2495.0
            channel_ticks = [(CHANNELS_2_4GHZ[ch], f"Ch {ch}") for ch in CHANNELS_2_4GHZ]
        elif self.current_band == "5GHz":
            min_f, max_f = 5150.0, 5850.0
            channel_ticks = [(5000 + 5 * ch, f"Ch {ch}") for ch in RECOMMENDED_5GHZ_CHANNELS]
        else:  # Dual
            min_f, max_f = 2380.0, 5880.0
            channel_ticks = [(CHANNELS_2_4GHZ[1], "Ch 1"), (CHANNELS_2_4GHZ[6], "Ch 6"), (CHANNELS_2_4GHZ[11], "Ch 11"),
                             (5180, "Ch 36"), (5240, "Ch 48"), (5745, "Ch 149"), (5825, "Ch 165")]

        self.plot_widget.setXRange(min_f, max_f, padding=0.0)
        self.top_axis.setTicks([channel_ticks])

        # Redraw existing AP curves
        self._render_spectrum_curves()

    def _on_band_changed(self, index: int):
        bands = ["2.4GHz", "5GHz", "Dual"]
        self.current_band = bands[index]
        self.worker.set_intel_fft_enabled(self.intel_btn.isChecked(), self.current_band)
        self._update_plot_axis_limits()
        self._apply_table_filter()

    def _on_model_changed(self, index: int):
        self.curve_mode = "gaussian" if index == 0 else "ofdm"
        self._render_spectrum_curves()

    def _on_toggles_changed(self):
        self.show_fill = self.fill_checkbox.isChecked()
        self.show_cumulative = self.cumul_checkbox.isChecked()
        self.show_peak_hold = self.peak_checkbox.isChecked()
        self._render_spectrum_curves()

    def _on_simulated_toggled(self, checked: bool):
        self.worker.set_simulated(checked)
        mode_str = "Modo SIMULADOR (Demo)" if checked else "Modo HARDWARE REAL"
        self.statusBar().showMessage(f"Cambiado a {mode_str}")

    def _on_interval_changed(self, val: float):
        self.worker.set_interval(val)

    def _trigger_immediate_scan(self):
        self.statusBar().showMessage("Ejecutando escaneo manual...")
        # Signal background worker thread to execute scan immediately
        self.worker.trigger_scan_now()

    def _on_intel_fft_clicked(self):
        """Toggles hardware FFT spectral trace mode for Intel AX201."""
        is_active = self.intel_btn.isChecked()
        self.worker.set_intel_fft_enabled(is_active, self.current_band)

        if is_active:
            self.intel_btn.setStyleSheet("background-color: #00e5ff; color: #090b10; font-weight: bold;")
            avail, msg = LinuxIntelSpectralScanner.check_permissions()
            if avail:
                self.statusBar().showMessage("⚡ Captura FFT de Hardware Intel AX201 ACTIVADA y leyendo de debugfs.")
            else:
                self.statusBar().showMessage(f"⚡ Captura FFT ACTIVADA. (Nota: Para conectar directamente a debugfs ejecuta: sudo python main.py)")
        else:
            self.intel_btn.setStyleSheet("")
            self.statusBar().showMessage("Captura FFT de Hardware DESACTIVADA.")
            if self.fft_plot_item:
                self.plot_widget.removeItem(self.fft_plot_item)
                self.fft_plot_item = None
            if self.fft_hud_badge:
                self.plot_widget.removeItem(self.fft_hud_badge)
                self.fft_hud_badge = None

    def _on_fft_completed(self, freqs, powers):
        """Renders live hardware/PHY FFT spectral sweep line on spectrum plot."""
        if not self.intel_btn.isChecked() or freqs is None or len(freqs) == 0:
            return

        if self.fft_plot_item:
            self.plot_widget.removeItem(self.fft_plot_item)
        if self.fft_hud_badge:
            self.plot_widget.removeItem(self.fft_hud_badge)

        fft_pen = pg.mkPen(color="#00ffff", width=2.0, style=Qt.PenStyle.SolidLine)
        fill_color = QColor("#00ffff")
        fill_color.setAlpha(35)
        fft_brush = QBrush(fill_color)

        self.fft_plot_item = self.plot_widget.plot(freqs, powers, pen=fft_pen, fillLevel=-100, fillBrush=fft_brush)

        # HUD Badge on plot
        self.fft_hud_badge = pg.TextItem(text="⚡ TRAZA FFT INTEL AX201: EN VIVO", color="#00ffff", anchor=(1, 0))
        self.fft_hud_badge.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        max_f = freqs[-1] if len(freqs) > 0 else 2495.0
        self.fft_hud_badge.setPos(max_f, -22.0)
        self.plot_widget.addItem(self.fft_hud_badge)

    def _on_scan_completed(self, ap_list: List[Dict]):
        # Map existing APs by BSSID to preserve color and smooth RSSI transitions
        old_map = {ap.get("bssid"): ap for ap in self.ap_data_list if ap.get("bssid")}

        merged_aps = []
        for new_ap in ap_list:
            bssid = new_ap.get("bssid")
            if bssid and bssid in old_map:
                old_ap = old_map[bssid]
                new_ap["color"] = old_ap.get("color", new_ap.get("color"))
                new_ap["current_rssi"] = old_ap.get("current_rssi", new_ap.get("rssi", -70.0))
                new_ap["target_rssi"] = new_ap.get("rssi", -70.0)
            else:
                new_ap["current_rssi"] = new_ap.get("rssi", -70.0)
                new_ap["target_rssi"] = new_ap.get("rssi", -70.0)
            new_ap["display_rssi"] = new_ap["current_rssi"]
            merged_aps.append(new_ap)

        self.ap_data_list = merged_aps
        self.statusBar().showMessage(f"Escaneo completado: {len(ap_list)} redes Wi-Fi detectadas.")
        self._update_ap_table()
        self._update_congestion_analysis()
        self._render_spectrum_curves()

    def _on_animation_tick(self):
        """High-speed animation tick (40 Hz) for smooth signal gliding & continuous RF breathing jitter."""
        if self.ap_data_list:
            for ap in self.ap_data_list:
                curr = ap.get("current_rssi", -70.0)
                targ = ap.get("target_rssi", curr)
                diff = targ - curr

                if abs(diff) > 0.05:
                    ap["current_rssi"] = curr + diff * 0.15
                else:
                    ap["current_rssi"] = targ

                # Add subtle natural RF thermal breathing jitter (+-0.25 dBm)
                jitter = random.uniform(-0.25, 0.25)
                ap["display_rssi"] = ap["current_rssi"] + jitter

            # Re-render RF curves on Tab 1
            self._render_spectrum_curves()

            # Feed live physical RF measurements from Intel AX201 antenna into Wi-Fi Sensing Engine
            if hasattr(self, "sensing_engine"):
                self.sensing_engine.update_live_rf_data(self.ap_data_list)

        # Update Wi-Fi Sensing & Radar Pasivo step independently (runs in both simulation and live mode)
        if getattr(self, "sensing_active", False) and hasattr(self, "csi_curve_item"):
            csi_amps, spec_2d, telem = self.sensing_engine.step(0.025)
            self.csi_curve_item.setData(csi_amps)
            self.doppler_img_item.setImage(spec_2d, autoLevels=False, levels=[-30.0, 30.0])

            # Update plot titles and HUD labels with clear mode indicator
            if telem.get("capture_mode") == "kernel_module_live":
                if telem.get("hardware_active", False):
                    title_str = "⚡ 2. ESPECTROGRAMA STFT: HARDWARE REAL EN VIVO (Antena Intel AX201)"
                    self.telem_status_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #00ffff;")
                else:
                    title_str = "🛑 2. HARDWARE DESACTIVADO: Antena Wi-Fi Sin Señal"
                    self.telem_status_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #ff0055;")
            else:
                title_str = "🧪 2. ESPECTROGRAMA STFT: SIMULACIÓN MATEMÁTICA"
                self.telem_status_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #00ff88;")

            self.doppler_plot_widget.setTitle(title_str)
            self.telem_status_label.setText(telem["status_str"])
            self.telem_doppler_label.setText(f"Doppler Pico: {telem['doppler_peak_hz']:.1f} Hz")
            self.telem_vel_label.setText(f"Velocidad: {telem['estimated_velocity_ms']:.2f} m/s")
            self.telem_resp_label.setText(f"Respiración: {telem['breathing_bpm']:.0f} BPM")

    def _on_scan_error(self, err_msg: str):
        self.statusBar().showMessage(f"Error durante el escaneo: {err_msg}")

    def _render_spectrum_curves(self):
        """Generates and plots the RF spectral bell/OFDM curves for all APs."""
        # Clear existing curve items
        for item_dict in self.curve_items:
            self.plot_widget.removeItem(item_dict["curve_item"])
            if item_dict.get("text_item"):
                self.plot_widget.removeItem(item_dict["text_item"])
        self.curve_items.clear()

        if self.cumulative_item:
            self.plot_widget.removeItem(self.cumulative_item)
            self.cumulative_item = None

        if self.peak_hold_item:
            self.plot_widget.removeItem(self.peak_hold_item)
            self.peak_hold_item = None

        # Filter APs by current active band view
        if self.current_band == "2.4GHz":
            filtered_aps = [ap for ap in self.ap_data_list if ap.get("band") == "2.4GHz" or ap.get("channel", 1) <= 14]
            freq_axis = np.linspace(2390.0, 2495.0, 600)
        elif self.current_band == "5GHz":
            filtered_aps = [ap for ap in self.ap_data_list if ap.get("band") == "5GHz" or ap.get("channel", 1) > 14]
            freq_axis = np.linspace(5150.0, 5850.0, 800)
        else:  # Dual
            filtered_aps = self.ap_data_list
            freq_axis = np.linspace(2380.0, 5880.0, 1200)

        all_curves_dbm = []

        for ap in filtered_aps:
            bssid = ap.get("bssid", "")
            if bssid in self.disabled_bssids:
                continue

            f_center = ap.get("freq_mhz", channel_to_freq(ap.get("channel", 1)))
            rssi = ap.get("display_rssi", ap.get("current_rssi", ap.get("rssi", DEFAULT_NOISE_FLOOR_DBM)))
            bw = ap.get("bandwidth_mhz", 20.0)
            color_hex = ap.get("color", "#00ff88")

            # Highlight selected AP with thicker line and bright color
            is_selected = (bssid == self.selected_ap_bssid)
            line_width = 3.5 if is_selected else 2.0
            qcolor = QColor(color_hex)

            # Generate mathematical curve
            if self.curve_mode == "gaussian":
                curve_dbm = generate_gaussian_curve(freq_axis, f_center, rssi, bw)
            else:
                curve_dbm = generate_ofdm_mask_curve(freq_axis, f_center, rssi, bw)

            all_curves_dbm.append(curve_dbm)

            # Plot curve
            pen = pg.mkPen(color=qcolor, width=line_width)

            if self.show_fill:
                fill_color = QColor(qcolor)
                fill_color.setAlpha(60 if not is_selected else 120)
                brush = QBrush(fill_color)
                plot_item = self.plot_widget.plot(freq_axis, curve_dbm, pen=pen, fillLevel=-100, fillBrush=brush)
            else:
                plot_item = self.plot_widget.plot(freq_axis, curve_dbm, pen=pen)

            # Add SSID label on top of peak
            text_item = None
            if rssi > -85.0:
                ssid_str = ap.get("ssid", "")[:15]
                text_item = pg.TextItem(text=f"{ssid_str}\n({rssi:.0f}dBm)", color=qcolor, anchor=(0.5, 1.1))
                text_item.setPos(f_center, rssi)
                text_item.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
                self.plot_widget.addItem(text_item)

            self.curve_items.append({
                "ap": ap,
                "curve_item": plot_item,
                "text_item": text_item,
                "freq_axis": freq_axis,
                "curve_dbm": curve_dbm
            })

        # Render Non-WiFi Interferer if selected
        non_wifi_idx = self.non_wifi_combo.currentIndex()
        if non_wifi_idx > 0:
            interferer_keys = ["none", "microwave", "bluetooth", "video_cam", "radar_5g"]
            itype = interferer_keys[non_wifi_idx]
            inter_curve, inter_label, inter_fc, inter_color = generate_non_wifi_interferer_curve(freq_axis, itype)

            if np.max(inter_curve) > DEFAULT_NOISE_FLOOR_DBM + 1.0:
                all_curves_dbm.append(inter_curve)
                ipen = pg.mkPen(color=QColor(inter_color), width=2.5, style=Qt.PenStyle.DashDotLine)
                if self.show_fill:
                    fcolor = QColor(inter_color)
                    fcolor.setAlpha(80)
                    ibrush = QBrush(fcolor)
                    iplot = self.plot_widget.plot(freq_axis, inter_curve, pen=ipen, fillLevel=-100, fillBrush=ibrush)
                else:
                    iplot = self.plot_widget.plot(freq_axis, inter_curve, pen=ipen)

                peak_val = np.max(inter_curve)
                itext = pg.TextItem(text=f"{inter_label}\n({peak_val:.0f}dBm)", color=QColor(inter_color), anchor=(0.5, 1.1))
                itext.setPos(inter_fc, peak_val)
                itext.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
                self.plot_widget.addItem(itext)

                self.curve_items.append({
                    "ap": {"ssid": inter_label, "bssid": "NO-WIFI", "rssi": peak_val, "channel": freq_to_channel(inter_fc)[0], "freq_mhz": inter_fc, "bandwidth_mhz": 20.0, "security": "Non-WiFi RF", "band": freq_to_channel(inter_fc)[1]},
                    "curve_item": iplot,
                    "text_item": itext,
                    "freq_axis": freq_axis,
                    "curve_dbm": inter_curve
                })

        # Render Total Cumulative Energy Envelope if enabled
        if self.show_cumulative and all_curves_dbm:
            cumul_dbm = compute_cumulative_spectrum(all_curves_dbm)
            cumul_pen = pg.mkPen(color="#ffffff", width=2.0, style=Qt.PenStyle.DashLine)
            self.cumulative_item = self.plot_widget.plot(freq_axis, cumul_dbm, pen=cumul_pen)

            # Update Peak Hold
            if self.show_peak_hold:
                if self.peak_hold_data is None or len(self.peak_hold_data) != len(cumul_dbm):
                    self.peak_hold_data = cumul_dbm.copy()
                else:
                    self.peak_hold_data = np.maximum(self.peak_hold_data, cumul_dbm)

                peak_pen = pg.mkPen(color="#ff007f", width=1.5, style=Qt.PenStyle.DotLine)
                self.peak_hold_item = self.plot_widget.plot(freq_axis, self.peak_hold_data, pen=peak_pen)

    def _update_ap_table(self):
        """Populates AP Table Widget with latest scanned networks."""
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(0)

        filter_text = self.filter_input.text().lower().strip()
        row = 0

        for ap in self.ap_data_list:
            ssid = ap.get("ssid", "")
            bssid = ap.get("bssid", "")

            # Search filter check
            if filter_text and (filter_text not in ssid.lower() and filter_text not in bssid.lower()):
                continue

            self.table.insertRow(row)

            # Checkable color box (Column 0)
            color_item = QTableWidgetItem("  ")
            color_item.setBackground(QColor(ap.get("color", "#00ff88")))
            color_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            is_enabled = (bssid not in self.disabled_bssids)
            color_item.setCheckState(Qt.CheckState.Checked if is_enabled else Qt.CheckState.Unchecked)
            self.table.setItem(row, 0, color_item)

            self.table.setItem(row, 1, QTableWidgetItem(ssid))
            self.table.setItem(row, 2, QTableWidgetItem(bssid))

            rssi_val = ap.get("rssi", -100)
            self.table.setItem(row, 3, QTableWidgetItem(f"{rssi_val:.1f} dBm"))

            pct_val = ap.get("signal_percent", convert_dbm_to_percent(rssi_val))
            self.table.setItem(row, 4, QTableWidgetItem(f"{pct_val}%"))

            self.table.setItem(row, 5, QTableWidgetItem(str(ap.get("channel", 1))))
            self.table.setItem(row, 6, QTableWidgetItem(f"{ap.get('freq_mhz', 2412)} MHz"))
            self.table.setItem(row, 7, QTableWidgetItem(f"{ap.get('bandwidth_mhz', 20.0):.0f} MHz"))
            self.table.setItem(row, 8, QTableWidgetItem(ap.get("security", "Unknown")))
            self.table.setItem(row, 9, QTableWidgetItem(ap.get("band", "2.4GHz")))

            # Store BSSID in hidden data role
            self.table.item(row, 1).setData(Qt.ItemDataRole.UserRole, bssid)
            row += 1

        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)
        self.ap_count_label.setText(f"Redes detectadas: {row} (Total: {len(self.ap_data_list)})")

    def _apply_table_filter(self):
        self._update_ap_table()

    def _on_table_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            row = item.row()
            bssid_item = self.table.item(row, 1)
            if bssid_item:
                bssid = bssid_item.data(Qt.ItemDataRole.UserRole)
                if item.checkState() == Qt.CheckState.Unchecked:
                    self.disabled_bssids.add(bssid)
                else:
                    self.disabled_bssids.discard(bssid)
                self._render_spectrum_curves()

    def _show_all_aps(self):
        """Re-enables curve plotting for all APs."""
        self.disabled_bssids.clear()
        self._update_ap_table()
        self._render_spectrum_curves()

    def _hide_all_aps(self):
        """Disables curve plotting for all APs."""
        for ap in self.ap_data_list:
            bssid = ap.get("bssid")
            if bssid:
                self.disabled_bssids.add(bssid)
        self._update_ap_table()
        self._render_spectrum_curves()

    def _isolate_selected_ap(self):
        """Hides all APs except the currently selected network."""
        selected_rows = self.table.selectionModel().selectedRows()
        if selected_rows:
            row = selected_rows[0].row()
            bssid_item = self.table.item(row, 1)
            if bssid_item:
                target_bssid = bssid_item.data(Qt.ItemDataRole.UserRole)
                self.selected_ap_bssid = target_bssid
                self.disabled_bssids.clear()
                for ap in self.ap_data_list:
                    bssid = ap.get("bssid")
                    if bssid and bssid != target_bssid:
                        self.disabled_bssids.add(bssid)
                self._update_ap_table()
                self._render_spectrum_curves()

    def _on_table_row_selected(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if selected_rows:
            row = selected_rows[0].row()
            bssid_item = self.table.item(row, 1)
            if bssid_item:
                self.selected_ap_bssid = bssid_item.data(Qt.ItemDataRole.UserRole)
                self._render_spectrum_curves()

    def _update_congestion_analysis(self):
        """Calculates channel congestion rating and clean channel recommendations."""
        res_24 = analyze_channel_congestion(self.ap_data_list, band="2.4GHz")
        res_5 = analyze_channel_congestion(self.ap_data_list, band="5GHz")

        if res_24:
            best_24 = res_24[0]
            self.recommend_label_24.setText(
                f"🟢 Canal 2.4 GHz Recomendado: Canal {best_24['channel']} ({best_24['freq_mhz']} MHz) "
                f"-> Estado: {best_24['rating']} ({best_24['ap_count']} APs)"
            )

        if res_5:
            best_5 = res_5[0]
            self.recommend_label_5.setText(
                f"🔵 Canal 5 GHz Recomendado: Canal {best_5['channel']} ({best_5['freq_mhz']} MHz) "
                f"-> Estado: {best_5['rating']} ({best_5['ap_count']} APs)"
            )

        # Update detailed table
        combined = res_24 + res_5
        self.congestion_table.setRowCount(len(combined))

        for idx, item in enumerate(combined):
            self.congestion_table.setItem(idx, 0, QTableWidgetItem(f"Canal {item['channel']}"))
            self.congestion_table.setItem(idx, 1, QTableWidgetItem(f"{item['freq_mhz']} MHz"))
            self.congestion_table.setItem(idx, 2, QTableWidgetItem(str(item['ap_count'])))

            max_pow = f"{item['max_rssi_dbm']:.1f} dBm" if item['ap_count'] > 0 else "N/A"
            self.congestion_table.setItem(idx, 3, QTableWidgetItem(max_pow))
            self.congestion_table.setItem(idx, 4, QTableWidgetItem(f"{item['total_energy_score']:.1f}"))

            rating_item = QTableWidgetItem(item['rating'])
            if "Excelente" in item['rating']:
                rating_item.setForeground(QColor("#00ff88"))
            elif "Bueno" in item['rating']:
                rating_item.setForeground(QColor("#00e5ff"))
            elif "Moderado" in item['rating']:
                rating_item.setForeground(QColor("#ffe600"))
            else:
                rating_item.setForeground(QColor("#ff007f"))

            self.congestion_table.setItem(idx, 5, rating_item)

    def _on_mouse_moved(self, pos):
        """Crosshair inspection tooltip when mouse moves over the spectrum plot."""
        if self.plot_widget.sceneBoundingRect().contains(pos):
            mouse_point = self.plot_widget.getPlotItem().vb.mapSceneToView(pos)
            freq_mhz = mouse_point.x()
            power_dbm = mouse_point.y()

            # Update crosshair position
            self.v_line.setPos(freq_mhz)
            self.h_line.setPos(power_dbm)

            ch_num, band_str = freq_to_channel(freq_mhz)

            # Find matching AP under cursor
            matching_ap = "Ninguna"
            for item_dict in self.curve_items:
                ap = item_dict["ap"]
                f_center = ap.get("freq_mhz", 2412)
                bw = ap.get("bandwidth_mhz", 20.0)
                if abs(freq_mhz - f_center) <= (bw / 2.0):
                    matching_ap = f"{ap.get('ssid')} ({ap.get('rssi'):.0f}dBm)"
                    break

    def _create_wifi_sensing_tab(self) -> QWidget:
        """Creates Tab 2: Wi-Fi Sensing & Micro-Doppler Passive Radar Visualizer."""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Control Bar for Radar
        ctrl_box = QFrame()
        ctrl_box.setStyleSheet("QFrame { background-color: #13172a; border-radius: 8px; border: 1px solid #232a40; }")
        ctrl_layout = QHBoxLayout(ctrl_box)
        ctrl_layout.setContentsMargins(12, 8, 12, 8)
        ctrl_layout.setSpacing(12)

        title = QLabel("🦇 Wi-Fi Sensing & Radar Pasivo (CSI)")
        title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        title.setStyleSheet("color: #00e5ff;")
        ctrl_layout.addWidget(title)

        ctrl_layout.addWidget(QLabel("Origen:"))
        self.capture_source_combo = QComboBox()
        self.capture_source_combo.addItems([
            "Simulación Matemática (Perfiles)",
            "⚡ Hardware Real (Módulo Kernel /proc/iwlwifi_csi)"
        ])
        self.capture_source_combo.currentIndexChanged.connect(self._on_capture_source_changed)
        ctrl_layout.addWidget(self.capture_source_combo)

        ctrl_layout.addWidget(QLabel("Actividad:"))
        self.sensing_mode_combo = QComboBox()
        self.sensing_mode_combo.addItems([
            "🚶 Persona Caminando (Doppler ±15 Hz)",
            "🧘 Reposo / Monitoreo Respiratorio (~0.3 Hz / 16 BPM)",
            "🚨 Caída Súbita (Ráfaga de Aceleración Vertical)",
            "👋 Gesto de Mano (Sensor Gestual ±25 Hz)"
        ])
        self.sensing_mode_combo.currentIndexChanged.connect(self._on_sensing_mode_changed)
        ctrl_layout.addWidget(self.sensing_mode_combo)

        ctrl_layout.addWidget(QLabel("Mapa de Color:"))
        self.colormap_combo = QComboBox()
        self.colormap_combo.addItems(["Neón Radar Oscuro", "Viridis", "Inferno", "Plasma"])
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        ctrl_layout.addWidget(self.colormap_combo)

        self.trigger_burst_btn = QPushButton("💥 Probar Reacción Física")
        self.trigger_burst_btn.setStyleSheet("background-color: #ff007f; color: #ffffff; font-weight: bold;")
        self.trigger_burst_btn.clicked.connect(lambda: self.sensing_engine.trigger_motion_burst(35.0))
        ctrl_layout.addWidget(self.trigger_burst_btn)

        self.sensing_play_btn = QPushButton("⏸ Pausar Radar")
        self.sensing_play_btn.setCheckable(True)
        self.sensing_play_btn.clicked.connect(self._on_sensing_play_toggled)
        ctrl_layout.addWidget(self.sensing_play_btn)

        layout.addWidget(ctrl_box)

        # Main Splitter for Radar (Top: 2 Plots, Bottom: Telemetry Panel)
        radar_splitter = QSplitter(Qt.Orientation.Vertical)

        # Top Horizontal Splitter: Left = CSI 64 Subcarrier Amplitude, Right = 2D STFT Micro-Doppler Spectrogram
        top_h_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Plot 1: CSI Subcarrier Amplitude
        self.csi_plot_widget = pg.PlotWidget(title="1. Respuesta de Canal CSI (|H(f)| 64 Subportadoras OFDM)")
        self.csi_plot_widget.setLabel("left", "Amplitud |H(f)|")
        self.csi_plot_widget.setLabel("bottom", "Subportadora OFDM (k)")
        self.csi_plot_widget.setYRange(0, 1000, padding=0)
        self.csi_plot_widget.showGrid(x=True, y=True, alpha=0.3)
        self.csi_curve_item = self.csi_plot_widget.plot(
            pen=pg.mkPen(color="#00ff88", width=2.0),
            fillLevel=0,
            fillBrush=QBrush(QColor(0, 255, 136, 40))
        )
        top_h_splitter.addWidget(self.csi_plot_widget)

        # Plot 2: Micro-Doppler STFT Spectrogram (2D Waterfall Heatmap)
        self.doppler_plot_widget = pg.PlotWidget(title="2. Espectrograma Micro-Doppler STFT (Mueve el mouse sobre el gráfico)")
        self.doppler_plot_widget.setLabel("left", "Frecuencia Doppler (Hz)", units="")
        self.doppler_plot_widget.setLabel("bottom", "Muestras de Tiempo (STFT Window)", units="")
        self.doppler_img_item = pg.ImageItem()
        self.doppler_plot_widget.addItem(self.doppler_img_item)
        self.doppler_plot_widget.scene().sigMouseMoved.connect(self._on_radar_mouse_moved)
        top_h_splitter.addWidget(self.doppler_plot_widget)

        top_h_splitter.setSizes([450, 550])
        radar_splitter.addWidget(top_h_splitter)

        # Bottom Panel: Telemetry & Human Activity Status Box
        telem_group = QGroupBox("📊 Telemetría de Sensado Wi-Fi & Estado de Actividad Humana")
        telem_layout = QHBoxLayout(telem_group)

        self.telem_status_label = QLabel("🚶 Persona Caminando en la Habitación")
        self.telem_status_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #00ff88;")
        telem_layout.addWidget(self.telem_status_label)

        telem_layout.addStretch()

        self.telem_doppler_label = QLabel("Doppler Pico: 0.0 Hz")
        self.telem_doppler_label.setStyleSheet("font-size: 13px; color: #00e5ff; font-weight: bold;")
        telem_layout.addWidget(self.telem_doppler_label)

        telem_layout.addSpacing(20)

        self.telem_vel_label = QLabel("Velocidad: 0.0 m/s")
        self.telem_vel_label.setStyleSheet("font-size: 13px; color: #ffe600; font-weight: bold;")
        telem_layout.addWidget(self.telem_vel_label)

        telem_layout.addSpacing(20)

        self.telem_resp_label = QLabel("Respiración: 16 BPM")
        self.telem_resp_label.setStyleSheet("font-size: 13px; color: #ff007f; font-weight: bold;")
        telem_layout.addWidget(self.telem_resp_label)

        radar_splitter.addWidget(telem_group)
        radar_splitter.setSizes([550, 120])

        layout.addWidget(radar_splitter)
        self._apply_sensing_colormap()
        return container

    def _apply_sensing_colormap(self):
        cmap_name = self.colormap_combo.currentText()
        if "Viridis" in cmap_name:
            cmap = pg.colormap.get('viridis')
        elif "Inferno" in cmap_name:
            cmap = pg.colormap.get('inferno')
        elif "Plasma" in cmap_name:
            cmap = pg.colormap.get('plasma')
        else:
            colors = [
                (9, 11, 16),
                (0, 40, 100),
                (0, 229, 255),
                (0, 255, 136),
                (255, 230, 0),
                (255, 0, 127)
            ]
            cmap = pg.ColorMap(pos=np.linspace(0.0, 1.0, len(colors)), color=colors)

        self.doppler_img_item.setLookupTable(cmap.getLookupTable(start=0.0, stop=1.0, alpha=False))

    def _on_capture_source_changed(self, index: int):
        if index == 1:
            mode = "kernel_module_live"
            self.sensing_mode_combo.setEnabled(False)
            self.statusBar().showMessage("⚡ Hardware Real Activo: Capturando señales electromagnéticas del entorno en vivo (/proc/iwlwifi_csi)...")
        else:
            mode = "simulated"
            self.sensing_mode_combo.setEnabled(True)
            self.statusBar().showMessage("Modo de Sensado: Simulación de Actividades Humana")
        self.sensing_engine.set_capture_mode(mode)

    def _on_sensing_mode_changed(self, index: int):
        modes = ["walking", "still", "fall", "gesture"]
        if index < len(modes):
            self.sensing_engine.set_activity_mode(modes[index])

    def _on_colormap_changed(self, index: int):
        self._apply_sensing_colormap()

    def _on_sensing_play_toggled(self, checked: bool):
        self.sensing_active = not checked
        if checked:
            self.sensing_play_btn.setText("▶ Reanudar Radar")
            self.sensing_play_btn.setStyleSheet("background-color: #ff007f; color: #ffffff;")
        else:
            self.sensing_play_btn.setText("⏸ Pausar Radar")
            self.sensing_play_btn.setStyleSheet("")

    def _on_radar_mouse_moved(self, pos):
        if hasattr(self, 'doppler_plot_widget') and self.doppler_plot_widget.sceneBoundingRect().contains(pos):
            self.sensing_engine.trigger_motion_burst(16.0)

    def closeEvent(self, event):
        """Clean shutdown of background scan worker thread and process termination."""
        import os
        self.anim_timer.stop()
        self.worker.stop()
        event.accept()
        os._exit(0)
