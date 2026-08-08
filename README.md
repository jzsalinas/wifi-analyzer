# 📻 Analizador de Espectro Wi-Fi Simulado (Python / PyQtGraph)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![GUI Framework](https://img.shields.io/badge/GUI-PyQt6%20%7C%20PyQtGraph-00e5ff.svg)](https://www.pyqtgraph.org/)

Aplicación de escritorio multiplataforma en Python que simula un **Analizador de Espectro de Radiofrecuencia (RF)** profesional utilizando escaneos en tiempo real ("Site Survey") de la tarjeta de red Wi-Fi del equipo y barridos espectrales PHY por hardware en Intel AX201.

> **Nota para Estudiantes de Radiofrecuencia:**
> Las tarjetas Wi-Fi convencionales no entregan muestras de espectro crudo IQ como un Software Defined Radio (SDR). Esta aplicación extrae los parámetros de trama de baliza (*beacon frames*): **SSID, RSSI (dBm), Canal, Frecuencia central y Ancho de banda (20/40/80 MHz)**, y reconstruye matemáticamente la representación espectral de la señal usando curvas **Gaussianas** y máscaras de transmisión **OFDM (802.11a/g/n/ac/ax)**, combinadas con trazas del suelo de ruido de la capa física (PHY).

---

## 🌟 Características Principales

1. **Escaneo Continuo y Asíncrono (`QThread`)**:
   - Escanea el entorno en segundo plano sin congelar la interfaz gráfica a 60 FPS.
   - Soporte nativo multiplataforma de escaneo:
     - **Linux Direct Kernel (`iw`)**: Acceso nativo bajo `sudo` para captura directa a nivel de kernel.
     - **Linux (`nmcli`)**: NetworkManager ultra rápido para usuarios estándar.
     - **Windows**: `netsh wlan show networks mode=bssid`.
     - **macOS**: `airport` CLI.
     - **Fallback Python**: `pywifi`.
2. **Visualización Espectral Estilo Osciloscopio/Analizador**:
   - Estética oscura profesional (`#090b10`) con trazos neón brillantes por punto de acceso.
   - **Forma de Onda de Señales**: Selección entre **Campana Gaussiana** (Full Width at Half Maximum = Ancho de banda) o **Máscara OFDM Flat-top** (802.11).
   - **Superposición y Congestión Espectral**: Las redes en canales coincidentes o adyacentes se superponen de manera semi-transparente, permitiendo visualizar la interferencia co-canal.
   - **Envolvente de Potencia Acumulada**: Suma matemática de potencia lineal en mW convertida a dBm $P_{\text{total}}(f) = 10 \log_{10} \sum 10^{S_i(f)/10}$.
   - **Peak Hold Trace**: Traza opcional para mantener picos históricos de intensidad.
   - **Simulación de Interferencias No-WiFi (ISM)**: Permite inyectar fuentes de ruido que no usan protocolo Wi-Fi (ej. **Hornos de Microondas, Bluetooth FHSS, Cámaras Inalámbricas FM y Radares DFS 5GHz**).
   - **Captura FFT de Hardware Real (`Intel AX201`)**: Traza espectral PHY cian neón en tiempo real leyendo muestras de `debugfs` en `/sys/kernel/debug/iwlwifi/*/iwlmvm/`.
3. **Aislamiento Visual y Selección Individual de Redes**:
   - Casillas de verificación individuales (`Columna "Ver"`) por cada red, con memoria **persistente por dirección MAC (BSSID)**.
   - Botones de acción masiva sobre la tabla: **`☑ Mostrar Todas`**, **`☐ Ocultar Todas`** y **`🎯 Aislar Seleccionada`**.
4. **Selector de Bandas y Canales**:
   - **Banda 2.4 GHz**: Canales 1 al 14 ($2390\text{ MHz} - 2495\text{ MHz}$).
   - **Banda 5 GHz**: Canales UNII 36 al 165 ($5150\text{ MHz} - 5850\text{ MHz}$).
   - **Modo Dual**: Vista panorámica del espectro completo.
5. **Motor de Diagnóstico & Recomendación de Canales Limpios**:
   - Analiza el número de APs y el nivel de interferencia por canal.
   - Sugiere automáticamente los canales más despejados en 2.4 GHz (1, 6, 11) y 5 GHz.

---

## 📐 Fundamento Matemático de la Simulación RF

Cada red Wi-Fi detectada se modela mediante su frecuencia central $f_c$, su nivel de potencia de recepción $P_{\text{peak}} = \text{RSSI}$ (dBm) y su ancho de canal $W$ ($20\text{ MHz}, 40\text{ MHz}, 80\text{ MHz}$).

### 1. Campana Gaussiana
En el dominio lineal de potencia (mW):
$$P_{\text{lin}}(f) = P_{\text{floor, lin}} + \left( P_{\text{peak, lin}} - P_{\text{floor, lin}} \right) \cdot \exp\left( - \frac{(f - f_c)^2}{2 \sigma^2} \right)$$
donde la desviación estándar $\sigma$ se ajusta según el ancho a media altura (FWHM):
$$\sigma = \frac{W}{2 \sqrt{2 \ln 2}} \approx \frac{W}{2.35482}$$

### 2. Conversión a dBm y Suelo de Ruido Térmico
$$S(f) = 10 \log_{10} \left( P_{\text{lin}}(f) \right)$$
El suelo de ruido térmico (*Thermal Noise Floor*) constante observado a $-96\text{ dBm}$ obedece a la fórmula de Johnson–Nyquist a temperatura ambiente ($25^\circ\text{C}$):
$$N = k \cdot T \cdot B$$

---

## 🚀 Instalación y Requisitos

### Requisitos de Software
- **Python 3.8+**
- `PyQt6`
- `pyqtgraph`
- `numpy`
- `pywifi` (Opcional)

### Pasos de Instalación

1. **Clonar o descargar el repositorio**:
   ```bash
   git clone https://github.com/tu-usuario/wifi-analyzer.git
   cd wifi-analyzer
   ```

2. **Crear y activar un entorno virtual**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate        # En Linux / macOS
   # venv\Scripts\activate         # En Windows
   ```

3. **Instalar dependencias**:
   ```bash
   pip install -r requirements.txt
   ```

---

## 🖥️ Uso de la Aplicación

### Ejecución Estándar con Permisos para Hardware FFT:
```bash
sudo ./venv/bin/python main.py
```

### Ejecución Estándar (Modo Usuario):
```bash
python main.py
```

### Modo Simulación / Demostración (VMs o pruebas sin Wi-Fi):
```bash
python main.py --simulated
```

---

## 🛠️ Estructura del Proyecto

```text
wifi-analyzer/
├── main.py                     # Punto de entrada de la aplicación
├── wifi_analyzer/
│   ├── __init__.py             # Inicialización de paquete
│   ├── scanner.py              # Escáner asíncrono, iw/nmcli/airport/netsh e Intel FFT
│   ├── rf_math.py              # Modelo matemático espectral (Gaussiana/OFDM/Ruido)
│   └── gui.py                  # Interfaz gráfica PyQt6 + PyQtGraph en 2 filas
├── requirements.txt            # Dependencias Python
├── LICENSE                     # Licencia MIT
└── README.md                   # Documentación principal
```

---

## 📄 Licencia

Este proyecto está bajo la Licencia **MIT**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
