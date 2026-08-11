# Analizador de Espectro Wi-Fi & Radar Pasivo Wi-Fi Sensing (CSI Micro-Doppler)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![Linux Kernel](https://img.shields.io/badge/Linux%20Kernel-6.x%20%7C%207.x-orange.svg)](https://www.kernel.org/)
[![GUI Framework](https://img.shields.io/badge/GUI-PyQt6%20%7C%20PyQtGraph-00e5ff.svg)](https://www.pyqtgraph.org/)

Aplicación de escritorio profesional en Python que combina un **Analizador de Espectro de Radiofrecuencia (RF)** para redes Wi-Fi en tiempo real ("Site Survey") y un **Radar Pasivo Wi-Fi Sensing Micro-Doppler** impulsado por extracción de Información de Estado del Canal (CSI) en subportadoras OFDM capturadas a través de un **ESP32-S3** vía Puerto Serie.

---

## Historial: Limitaciones del Hardware Intel (AX201)
Inicialmente, este proyecto buscaba extraer datos CSI nativos desde una tarjeta Wi-Fi de PC (Intel AX201) parcheando el módulo del kernel de Linux `iwlmvm.ko`. Sin embargo, se descubrió que **el firmware binario cerrado de Intel (`ucode`) descarta los coeficientes $I/Q$ puros a nivel de DSP** y no los expone al bus PCIe del sistema operativo. Por ende, es imposible obtener lecturas CSI limpias usando controladores Intel estándar sin modificar profundamente el microcódigo interno de la tarjeta. Debido a esto, el proyecto migró al uso de hardware IoT especializado (ESP32-S3) con soporte CSI oficial.

---

## Características Principales

### Pestaña 1: Espectro RF (Site Survey & FFT Hardware)
1. **Escaneo Continuo y Asíncrono (`QThread`)**:
   - Escanea el entorno en segundo plano a 60 FPS usando `iw`, `nmcli`, `netsh` o `airport`.
2. **Formas de Onda Espectrales**:
   - **Campana Gaussiana** y **Máscara OFDM Flat-top (802.11a/g/n/ac/ax)**.
   - **Envolvente de Potencia Acumulada**: Suma de potencia lineal en mW $P_{\text{total}}(f) = 10 \log_{10} \sum 10^{S_i(f)/10}$.
   - **Peak Hold Trace**: Traza de picos históricos.
   - **Captura FFT**: Visualización espectral de componentes en frecuencia.

---

### Pestaña 2: Wi-Fi Sensing & Radar Pasivo (CSI Micro-Doppler)
1. **Respuesta de Canal CSI (|H(f)| 64 Subportadoras OFDM)**:
   - Visualización de la amplitud y fase de las 64 subportadoras en la banda de 20 MHz en escala de 0 a 700+.
2. **Espectrograma 2D Micro-Doppler STFT (Tiempo vs Frecuencia Doppler)**:
   - Cascada temporal en tiempo real de velocidad y firmas espectrales (Historial STFT de 3.2 segundos continuos).
   - **Filtro MTI (Moving Target Indicator)**: Cancela el 95% del ruido estático de paredes y resalta el movimiento del cuerpo y las manos en colores neón.
   - **Técnica Zero-Order Hold (Sample & Hold)**: Cuando el canal se queda en silencio (sin tráfico), el motor repite el último paquete (0 Hz Doppler) para evitar estallidos de ruido por fugas espectrales (Spectral Leakage), dibujando una línea recta perfecta.
3. **Sintonización de Hardware y Rendimiento**:
   - **Sintonización Dinámica al Vuelo**: Posibilidad de inyectar comandos `CMD:CH` por USB para cambiar el canal de escucha del ESP32 en tiempo real sin reiniciar el microcontrolador.
   - **Motor Anti-Lag (Auto-Purga Serial)**: Evita el efecto *Buffer Bloat* purgando automáticamente el buffer del OS si excede los 64 KB en canales muy congestionados, garantizando latencia 0 en la representación Doppler.
4. **Mapas de Color Seleccionables**: `Neón Radar Oscuro`, `Viridis`, `Inferno` y `Plasma`.

---

### Pestaña 3: Radar Espacial 3D
1. **Mapeo Espacial**:
   - Detección de presencia y movimiento en el espacio.
   - Traduce las variaciones de fase y amplitud del CSI en coordenadas espaciales o estimaciones de posicionamiento.
   - Preparado para interactuar con la topología de múltiples antenas del ESP32-S3 para estimación del Ángulo de Llegada (AoA).

---

## Hardware Soportado: ESP32-S3 (Wi-Fi Sensing)

Para recolectar la Información de Estado del Canal (CSI), este proyecto requiere un microcontrolador **ESP32-S3** conectado vía cable USB (Puerto Serie) a la computadora. El firmware del ESP32 está diseñado para usar la API nativa de Espressif y enviar la trama CSI pura por consola UART a 921600 baudios.

### Preparación del Firmware y Flasheo Automático
El proyecto incluye un script en Bash para instalar el compilador `arduino-cli` e inyectar el código C++ en tu placa de forma transparente.

1. **Configurar el Canal Wi-Fi**: El ESP32 operará en modo pasivo (promiscuo). Inicia por defecto en el Canal 2, pero ahora **puedes saltar de canal al vuelo desde la Pestaña 2** de la interfaz gráfica, sin necesidad de recompilar el código.
2. **Conectar y Flashear**: Conecta tu ESP32-S3 al PC. Asegúrate de forzar el **Modo Download** (Mantén presionado el botón `BOOT`, presiona y suelta `RST`, luego suelta `BOOT`).
3. **Ejecutar el Script**:
   ```bash
   ./flash_firmware.sh
   ```
   (El script otorgará permisos temporales al puerto `/dev/ttyACM0` y compilará/flasheará el firmware sin requerir permisos sudo para las librerías).
4. Presiona el botón `RST` de tu placa para iniciar el radar.

### Metodología de Prueba de Movimiento (Radar STFT)
Dado que el ESP32 actúa como un receptor pasivo, necesitas ondas electromagnéticas cruzando la habitación para detectar movimiento:
- Toma un teléfono móvil y conéctalo a la misma red Wi-Fi (2.4 GHz) cuyo canal configuraste.
- Genera tráfico continuo reproduciendo un video en 1080p o descargando un archivo grande.
- Aléjate unos metros del router e interpón tu cuerpo en el camino de la señal.
- Observa la **Pestaña 2**: El movimiento alterará la fase de la onda portadora y verás nacer firmas espectrales rojas/amarillas (Corrimiento Micro-Doppler) que se desvían de la línea central de 0 Hz cada vez que muevas los brazos o camines.

---

## Instalación y Ejecución

### 1. Clonar el repositorio e instalar dependencias
```bash
git clone https://github.com/jzsalinas/wifi-analyzer.git
cd wifi-analyzer

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Ejecutar la Aplicación
```bash
sudo ./venv/bin/python main.py
```

- Pestaña 1: Examina el espectro de radiofrecuencia de las APs locales.
- Pestaña 2 y 3: Selecciona **`Hardware Real (ESP32-S3 Serial)`** para iniciar las pruebas de sensado pasivo y mapeo espacial 3D con tu placa ESP32.

---

## Estructura del Proyecto

```text
wifi-analyzer/
├── main.py                     # Punto de entrada principal
├── wifi_analyzer/
│   ├── __init__.py
│   ├── scanner.py              # Escáner asíncrono e interfaz iw/nmcli/Intel FFT
│   ├── rf_math.py              # Modelo espectral Gaussiana / OFDM / Ruido Térmico
│   ├── sensing.py              # Motor Wi-Fi Sensing, STFT Doppler, Filtro MTI y Lector CSI
│   ├── spatial_3d.py           # Motor de renderizado 3D para Avatar y Radar Espacial
│   └── gui.py                  # UI PyQt6 + PyQtGraph en 3 Pestañas
├── requirements.txt            # Dependencias de Python
├── LICENSE                     # Licencia MIT
└── README.md                   # Documentación del proyecto
```

---

## Licencia

Este proyecto está bajo la Licencia **MIT**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
