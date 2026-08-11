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
    analyze_channel_congestion, channel_to_freq, freq_to_channel,
    CHANNELS_2_4GHZ, RECOMMENDED_5GHZ_CHANNELS, DEFAULT_NOISE_FLOOR_DBM
)
from wifi_analyzer.scanner import ScanWorker, convert_dbm_to_percent, LinuxIntelSpectralScanner, get_available_scanner, Esp32SerialScanner
from wifi_analyzer.sensing import WifiSensingEngine

# Import OpenGL 3D visualizer module safely
try:
    import pyqtgraph.opengl as gl
    HAS_OPENGL_3D = True
except Exception:
    HAS_OPENGL_3D = False

from wifi_analyzer.spatial_3d import Spatial3DEngine, HumanAvatar3DSkeleton

# Configure PyQtGraph global options for dark theme & OpenGL GPU acceleration
pg.setConfigOption("background", "#090b10")
pg.setConfigOption("foreground", "#d0d4e4")
pg.setConfigOption("useOpenGL", True)
pg.setConfigOption("enableExperimental", True)
pg.setConfigOptions(antialias=True)


class SpectrumAnalyzerWindow(QMainWindow):
    """Main Application Window for Wi-Fi Spectrum Analyzer."""

    def __init__(self, scan_interval: float = 3.0):
        super().__init__()
        self.setWindowTitle("Analizador de Espectro Wi-Fi & Radar Pasivo CSI v1.0")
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
        self.telem_status_label_tab3 = None

        # 3D Spatial Engine & Human Avatar Kinematics State
        self.spatial_3d_engine = Spatial3DEngine()
        self.avatar_skeleton = HumanAvatar3DSkeleton()
        self.gl_view = None
        self.gl_joints_item = None
        self.gl_bones_item = None
        self.gl_particles_item = None
        self.gl_router_node = None
        self.gl_laptop_node = None

        # Setup UI layout and styling
        self._apply_theme()
        self._init_ui()

        # Hardware mode is natively handled in sensing engine now

        # Scanner thread setup
        self.worker = ScanWorker(interval_sec=scan_interval)
        self.worker.scan_completed.connect(self._on_scan_completed)
        self.worker.fft_completed.connect(self._on_fft_completed)
        self.worker.scan_error.connect(self._on_scan_error)
        self.worker.start()

        # 50 FPS Animation Timer for smooth signal gliding & RF breathing
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(25)  # 40 Hz / 25 ms
        self.anim_timer.timeout.connect(self._on_animation_tick)
        self.anim_timer.start()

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
        self.main_tabs.addTab(tab2_widget, "🦇 Radar Pasivo (Micro-Doppler)")

        # --- Tab 3: 🌐 Avatar Humano 3D & Radar Espacial ---
        tab3_widget = self._create_3d_avatar_tab()
        self.main_tabs.addTab(tab3_widget, "🌐 Radar Espacial 3D")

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



        row1_layout.addStretch()
        main_ctrl_layout.addLayout(row1_layout)

        # Row 2: Non-WiFi Interference, Scan Interval, Intel FFT Toggle, and Scan Now Button
        row2_layout = QHBoxLayout()
        row2_layout.setSpacing(12)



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

        row2_layout.addWidget(QLabel("Antena Escáner:"))
        self.combo_scanner_hw = QComboBox()
        self.combo_scanner_hw.addItems(["💻 NATIVA (OS Wi-Fi)", "📡 ESP32-S3 (USB)"])
        self.combo_scanner_hw.currentIndexChanged.connect(self._on_scanner_hw_changed)
        row2_layout.addWidget(self.combo_scanner_hw)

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

    def _on_scanner_hw_changed(self, index: int):
        if index == 0:
            self.worker.scanner = get_available_scanner()
            self.intel_btn.setEnabled(True)
            self.statusBar().showMessage("Escáner cambiado a: NATIVA (SO)")
        else:
            self.worker.scanner = Esp32SerialScanner(self.sensing_engine)
            # Disable Intel FFT if ESP32 is selected
            if self.intel_btn.isChecked():
                self.intel_btn.setChecked(False)
                self._on_intel_fft_clicked()
            self.intel_btn.setEnabled(False)
            self.statusBar().showMessage("Escáner cambiado a: ESP32-S3 (USB)")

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
            self.fft_plot_item = None
        if self.fft_hud_badge:
            self.plot_widget.removeItem(self.fft_hud_badge)
            self.fft_hud_badge = None
            
        if powers is None:
            # Sudo / permissions / not supported error
            self.fft_hud_badge = pg.TextItem(text="⚠️ FFT Hardware NO Disponible (Faltan Permisos Sudo o Driver)", color="#ff4444", anchor=(1, 0))
            self.fft_hud_badge.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            max_f = freqs[-1] if len(freqs) > 0 else 2495.0
            self.fft_hud_badge.setPos(max_f, -22.0)
            self.plot_widget.addItem(self.fft_hud_badge)
            return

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
                # Direct assignment: no simulated smoothing, no artificial jitter
                ap["current_rssi"] = ap.get("target_rssi", -70.0)
                ap["display_rssi"] = ap["current_rssi"]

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
                title_str = "🧪 2. ESPECTROGRAMA STFT"
                self.telem_status_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #00ff88;")

            self.doppler_plot_widget.setTitle(title_str)
            self.telem_status_label.setText(telem["status_str"])
            self.telem_doppler_label.setText(f"Doppler Pico: {telem['doppler_peak_hz']:.1f} Hz")
            self.telem_vel_label.setText(f"Velocidad: {telem['estimated_velocity_ms']:.2f} m/s")
            self.telem_resp_label.setText(f"Respiración: {telem['breathing_bpm']:.0f} BPM")
            if hasattr(self, "telem_status_label_tab3") and self.telem_status_label_tab3 is not None:
                self.telem_status_label_tab3.setText(telem["status_str"])

        # Update 3D Spatial Radar (1. Laptop, 2. Router, 3. Red Targets in Motion)
        if hasattr(self, "spatial_3d_engine"):
            # Filter APs by the UI selected band to allow physical frequency experimentation
            if self.current_band == "2.4GHz":
                active_aps = [ap for ap in self.ap_data_list if ap.get("band") == "2.4GHz" or ap.get("channel", 1) <= 14]
            elif self.current_band == "5GHz":
                active_aps = [ap for ap in self.ap_data_list if ap.get("band") == "5GHz" or ap.get("channel", 1) > 14]
            else:
                active_aps = self.ap_data_list

            max_rssi = float(np.max([ap.get("display_rssi", -70.0) for ap in active_aps])) if active_aps else -65.0
            doppler_hz = telem.get("doppler_peak_hz", 0.0) if 'telem' in locals() else 0.0

            # 1. Update 3D Router Node Position (Yellow Sphere)
            rx, ry, rz, raz, rconf = self.spatial_3d_engine.estimate_router_3d_position(
                max_rssi, self.sensing_engine.csi_history
            )
            if hasattr(self, "gl_router_node") and self.gl_router_node is not None:
                self.gl_router_node.setData(pos=np.array([[rx, ry, rz]], dtype=np.float32))

            # 2. Update 3D Red Moving Targets (Puntos Rojos en Movimiento)
            doppler_peaks_data = telem.get("doppler_peaks_data", []) if 'telem' in locals() else []
            red_targets, red_trail, red_particles, info = self.spatial_3d_engine.update_targets(
                self.sensing_engine.csi_history, doppler_peaks_data, max_rssi
            )

            if hasattr(self, "gl_red_targets_item") and self.gl_red_targets_item is not None:
                self.gl_red_targets_item.setData(pos=red_targets)
                self.gl_red_trail_item.setData(pos=red_trail)
                self.gl_red_particles_item.setData(pos=red_particles)

            # 3. Update HUD Labels
            if hasattr(self, "lbl_3d_coords") and self.lbl_3d_coords is not None:
                self.lbl_3d_coords.setText(f"💻 Laptop (Centro) | 📡 Router: {max_rssi:.1f} dBm | Distancia: {np.sqrt(rx**2 + ry**2):.1f}m (X: {rx:+.1f} | Y: {ry:+.1f})")
                if info["target_count"] > 0:
                    status_str = f"🔴 {info['target_count']} Cuerpos en Movimiento DETECTADOS (Puntos Rojos en Vivo)"
                else:
                    status_str = "🟢 Espacio en Reposo Absoluto (0 Cuerpos en movimiento)"
                self.lbl_3d_geometry.setText(f"📐 {status_str} | Vel: {info['velocity_ms']:.2f} m/s")
                hw_str = "ESP32-S3 (1T1R)" if (telem.get("capture_mode") == "esp32_serial" if 'telem' in locals() else False) else "Intel AX201 MIMO 2x2"
                self.lbl_3d_confidence.setText(f"🎯 Confianza Radar: {rconf:.0f}% | Banda: {self.current_band} ({hw_str})")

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

        ctrl_layout.addWidget(QLabel("Mapa de Color:"))
        self.colormap_combo = QComboBox()
        self.colormap_combo.addItems(["Neón Radar Oscuro", "Viridis", "Inferno", "Plasma"])
        self.colormap_combo.currentIndexChanged.connect(self._on_colormap_changed)
        ctrl_layout.addWidget(self.colormap_combo)

        ctrl_layout.addSpacing(15)
        
        ctrl_layout.addWidget(QLabel("📡 Canal Wi-Fi:"))
        self.channel_spin = QSpinBox()
        self.channel_spin.setRange(1, 14)
        self.channel_spin.setValue(2) # Default firmware channel
        self.channel_spin.valueChanged.connect(self._on_csi_channel_changed)
        ctrl_layout.addWidget(self.channel_spin)

        ctrl_layout.addStretch()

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
        self.csi_plot_widget.setYRange(0, 200, padding=0)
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

        self.telem_status_label = QLabel("Esperando Inicialización...")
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

    def _create_3d_avatar_tab(self) -> QWidget:
        """Creates Tab 3: 🌐 Avatar Humano 3D & Radar Espacial (3D OpenGL Canvas + Kinematic Avatar)."""
        tab_container = QWidget()
        layout = QVBoxLayout(tab_container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # Top Control Bar for 3D Viewport
        ctrl_frame = QFrame()
        ctrl_frame.setStyleSheet("QFrame { background-color: #131722; border-radius: 8px; border: 1px solid #232838; }")
        ctrl_layout = QHBoxLayout(ctrl_frame)
        ctrl_layout.setContentsMargins(12, 8, 12, 8)

        title_lbl = QLabel("🌐 RASTREO ESPACIAL 3D: LAPTOP, ROUTER Y CUERPOS EN MOVIMIENTO")
        title_lbl.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        title_lbl.setStyleSheet("color: #00ff88;")
        ctrl_layout.addWidget(title_lbl)
        
        ctrl_layout.addSpacing(15)
        
        self.telem_status_label_tab3 = QLabel("Esperando Inicialización...")
        self.telem_status_label_tab3.setStyleSheet("font-size: 13px; font-weight: bold; color: #00e5ff;")
        ctrl_layout.addWidget(self.telem_status_label_tab3)

        ctrl_layout.addStretch()

        # Camera Preset Buttons
        cam_lbl = QLabel("🎥 Perspectiva 3D:")
        cam_lbl.setStyleSheet("color: #a0a8c0; font-weight: bold;")
        ctrl_layout.addWidget(cam_lbl)

        btn_iso = QPushButton("📐 Perspectiva ISO")
        btn_iso.clicked.connect(lambda: self._set_3d_camera("iso"))
        ctrl_layout.addWidget(btn_iso)

        btn_top = QPushButton("🔝 Vista Superior (Top-Down)")
        btn_top.clicked.connect(lambda: self._set_3d_camera("top"))
        ctrl_layout.addWidget(btn_top)

        btn_front = QPushButton("👤 Vista Frontal")
        btn_front.clicked.connect(lambda: self._set_3d_camera("front"))
        ctrl_layout.addWidget(btn_front)

        layout.addWidget(ctrl_frame)

        # Main 3D Viewport Splitter
        splitter = QSplitter(Qt.Orientation.Vertical)

        if HAS_OPENGL_3D:
            try:
                self.gl_view = gl.GLViewWidget()
                self.gl_view.setBackgroundColor("#080b12")
                self.gl_view.setCameraPosition(distance=7.5, elevation=25, azimuth=-45)

                # Add 3D Grid Floor (14m x 14m room)
                grid = gl.GLGridItem()
                grid.setSize(x=14, y=14, z=0)
                grid.setSpacing(x=1.0, y=1.0, z=1.0)
                grid.setColor((0, 229, 255, 60))
                self.gl_view.addItem(grid)

                # 1. 3D Laptop Antenna Node (Cyan Sphere at Center Origin 0, 0, 0.75m)
                laptop_pos = np.array([[0.0, 0.0, 0.75]], dtype=np.float32)
                self.gl_laptop_node = gl.GLScatterPlotItem(pos=laptop_pos, color=(0.0, 0.9, 1.0, 1.0), size=24, pxMode=True)
                self.gl_view.addItem(self.gl_laptop_node)

                # 2. 3D Wi-Fi Router Node (Yellow Sphere dynamically positioned by RSSI & MIMO AoA)
                router_pos = np.array([[0.0, -6.5, 0.45]], dtype=np.float32)
                self.gl_router_node = gl.GLScatterPlotItem(pos=router_pos, color=(1.0, 0.85, 0.0, 1.0), size=26, pxMode=True)
                self.gl_view.addItem(self.gl_router_node)

                # 3. 3D Moving Bodies / Red Targets (Puntos Rojos Neón - 0 iniciales)
                red_init = np.zeros((0, 3), dtype=np.float32)
                self.gl_red_targets_item = gl.GLScatterPlotItem(pos=red_init, color=(1.0, 0.1, 0.1, 1.0), size=24, pxMode=True)
                self.gl_view.addItem(self.gl_red_targets_item)

                # 3D Red Target Motion Trajectory Trail Line (Neon Red Line)
                self.gl_red_trail_item = gl.GLLinePlotItem(pos=np.zeros((0, 3), dtype=np.float32), color=(1.0, 0.2, 0.2, 0.9), width=3.0, mode='lines')
                self.gl_view.addItem(self.gl_red_trail_item)

                # 3D Red RF Particle Scatter Cloud (Neon Red Particles)
                self.gl_red_particles_item = gl.GLScatterPlotItem(pos=np.zeros((30, 3), dtype=np.float32), color=(1.0, 0.3, 0.3, 0.7), size=6, pxMode=True)
                self.gl_view.addItem(self.gl_red_particles_item)

                splitter.addWidget(self.gl_view)
            except Exception as e:
                fallback_lbl = QLabel(f"⚠️ OpenGL Error: {e}\nRepresentación 3D en modo seguro 2D.")
                fallback_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                splitter.addWidget(fallback_lbl)
        else:
            fallback_lbl = QLabel("⚠️ PyOpenGL no disponible. La vista 3D requiere PyOpenGL.")
            fallback_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            splitter.addWidget(fallback_lbl)

        # Bottom Spatial Telemetry HUD
        hud_box = QGroupBox("📡 Telemetría de Rastreo Tridimensional (Coordenadas Espaciales en Vivo)")
        hud_layout = QHBoxLayout(hud_box)
        hud_layout.setContentsMargins(16, 10, 16, 10)

        self.lbl_3d_coords = QLabel("📍 Coordenadas 3D (X, Y, Z): X: +0.00 m | Y: 2.20 m | Z: 1.00 m")
        self.lbl_3d_coords.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.lbl_3d_coords.setStyleSheet("color: #00ff88;")
        hud_layout.addWidget(self.lbl_3d_coords)

        hud_layout.addStretch()

        self.lbl_3d_geometry = QLabel("📐 Enlace: Distancia R: 2.20 m | Azimut: 0.0°")
        self.lbl_3d_geometry.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.lbl_3d_geometry.setStyleSheet("color: #00e5ff;")
        hud_layout.addWidget(self.lbl_3d_geometry)

        hud_layout.addStretch()

        self.lbl_3d_confidence = QLabel("🎯 Confianza de Rastreo: 96.5%")
        self.lbl_3d_confidence.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.lbl_3d_confidence.setStyleSheet("color: #ffaa00;")
        hud_layout.addWidget(self.lbl_3d_confidence)

        splitter.addWidget(hud_box)
        splitter.setSizes([600, 120])

        layout.addWidget(splitter)
        return tab_container

    def _set_3d_camera(self, mode: str):
        """Sets quick preset camera positions for 3D Viewport."""
        if not hasattr(self, "gl_view") or self.gl_view is None:
            return
        if mode == "iso":
            self.gl_view.setCameraPosition(distance=6.8, elevation=25, azimuth=-45)
        elif mode == "top":
            self.gl_view.setCameraPosition(distance=6.8, elevation=89, azimuth=0)
        elif mode == "front":
            self.gl_view.setCameraPosition(distance=6.8, elevation=5, azimuth=0)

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


    def _on_csi_channel_changed(self, channel: int):
        self.sensing_engine.set_channel(channel)
        self.statusBar().showMessage(f"📡 Comando enviado al ESP32: Cambiando al Canal {channel}...")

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
        pass
    def closeEvent(self, event):
        """Clean shutdown of background scan worker thread and process termination."""
        import os
        self.anim_timer.stop()
        self.worker.stop()
        event.accept()
        os._exit(0)
