# 📻 Analizador de Espectro Wi-Fi & Radar Pasivo Wi-Fi Sensing (CSI Micro-Doppler)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![Linux Kernel](https://img.shields.io/badge/Linux%20Kernel-6.x%20%7C%207.x-orange.svg)](https://www.kernel.org/)
[![GUI Framework](https://img.shields.io/badge/GUI-PyQt6%20%7C%20PyQtGraph-00e5ff.svg)](https://www.pyqtgraph.org/)

Aplicación de escritorio profesional en Python que combina un **Analizador de Espectro de Radiofrecuencia (RF)** para redes Wi-Fi en tiempo real ("Site Survey") y un **Radar Pasivo Wi-Fi Sensing Micro-Doppler** impulsado por extracción de Información de Estado del Canal (CSI) en 64 subportadoras OFDM mediante un módulo nativo en C para el Kernel de Linux 7.0 (`csi_extractor.ko`).

---

## 🌟 Características Principales

### 📡 Pestaña 1: Espectro RF (Site Survey & FFT Hardware)
1. **Escaneo Continuo y Asíncrono (`QThread`)**:
   - Escanea el entorno en segundo plano a 60 FPS usando `iw`, `nmcli`, `netsh` o `airport`.
2. **Formas de Onda Espectrales**:
   - **Campana Gaussiana** y **Máscara OFDM Flat-top (802.11a/g/n/ac/ax)**.
   - **Envolvente de Potencia Acumulada**: Suma de potencia lineal en mW $P_{\text{total}}(f) = 10 \log_{10} \sum 10^{S_i(f)/10}$.
   - **Peak Hold Trace**: Traza de picos históricos.
   - **Simulación de Interferencias No-WiFi**: Hornos microondas, Bluetooth FHSS, cámaras inalámbricas FM y radares DFS 5GHz.
   - **Captura FFT de Hardware Real (`Intel AX201`)**: Muestras PHY cian neón en tiempo real.

---

### 🦇 Pestaña 2: Wi-Fi Sensing & Radar Pasivo (CSI Micro-Doppler)
1. **Respuesta de Canal CSI (|H(f)| 64 Subportadoras OFDM)**:
   - Visualización de la amplitud y fase de las 64 subportadoras en la banda de 20 MHz en escala de 0 a 700+.
2. **Espectrograma 2D Micro-Doppler STFT (Tiempo vs Frecuencia Doppler)**:
   - Cascada temporal en tiempo real de velocidad y firmas espectrales.
   - **Filtro MTI (Moving Target Indicator)**: Cancela el 95% del ruido estático de paredes y resalta el movimiento del cuerpo y las manos en colores neón.
   - Escala de potencia física acoplada: Al apagar el router, la amplitud cae al piso (nivel ~9) y el espectrograma se oscurece.
3. **Mapas de Color Seleccionables**: `Neón Radar Oscuro`, `Viridis`, `Inferno` y `Plasma`.
4. **Perfiles de Actividad Humana**:
   - 🚶 Persona Caminando (Doppler $\pm 15\text{ Hz}$)
   - 🧘 Reposo / Monitoreo Respiratorio ($0.26\text{ Hz}$ / 16 BPM)
   - 🚨 Caída Súbita (Ráfaga de Aceleración Vertical)
   - 👋 Gesto de Mano (Sensor Gestual $\pm 25\text{ Hz}$)
5. **Interacción Física Directa**: Botón `💥 Probar Reacción Física` y respuesta al mover el cursor del mouse sobre el radar.

---

## ⚙️ Módulo Nativo de Kernel Linux (`csi_extractor.ko`)

El proyecto incluye un módulo nativo en C ubicado en `kernel_module/csi_extractor.c` compatible con Linux Kernel 6.x y 7.x (`proc_ops` API).

Expone la interfaz binaria en `/proc/iwlwifi_csi` con permisos `0666` para la lectura directa de paquetes complejas IQ ($I + jQ$).

### 🔑 Instalación y Enrolamiento MOK (Secure Boot / UEFI)

Si tu laptop tiene **Secure Boot (UEFI)** activado en la BIOS, el kernel bloqueará insertar módulos `.ko` no firmados con el error `Key was rejected by service`. Sigue estos pasos para autorizarlo:

#### PASO 1: Generar y enrolar la clave MOK local
Ejecuta en tu terminal:
```bash
./enroll_mok.sh
```
- Te solicitará ingresar una contraseña temporal de enrolamiento (ejemplo: `12345678`).

#### PASO 2: Autorizar en el reinicio (Pantalla Azul UEFI)
1. Reinicia tu computadora.
2. Al encender, aparecerá una pantalla azul titulada **`Perform MOK management`**.
3. Selecciona: **`Perform MOK management`** $\rightarrow$ **`Enroll MOK`** $\rightarrow$ **`Continue`** $\rightarrow$ **`Yes`**.
4. Ingresa la contraseña que creaste (ej: `12345678`) y selecciona **`Reboot`**.

#### PASO 3: Cargar el Módulo de Kernel
Una vez reiniciado Ubuntu, ejecuta:
```bash
sudo ./start_radar.sh
```
Verás el mensaje de confirmación:
`✅ MÓDULO DE KERNEL NATIVO ACTIVO EN /proc/iwlwifi_csi`

Para desmantelar el módulo ejecuta:
```bash
./stop_radar.sh
```

---

## 🚀 Instalación y Ejecución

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
- Pestaña 2: Selecciona **`⚡ Hardware Real (Módulo Kernel /proc/iwlwifi_csi)`** para iniciar las pruebas de sensado pasivo con tu antena Intel AX201.

---

## 🛠️ Estructura del Proyecto

```text
wifi-analyzer/
├── main.py                     # Punto de entrada principal
├── start_radar.sh              # Compila, firma MOK e inserta csi_extractor.ko
├── stop_radar.sh               # Desmonta el módulo csi_extractor.ko del kernel
├── enroll_mok.sh               # Genera claves MOK y las registra en mokutil para Secure Boot
├── MOK.der                     # Certificado público MOK (Firmado)
├── kernel_module/
│   ├── csi_extractor.c         # Código fuente en C para Linux Kernel 6.x / 7.x
│   └── Makefile                # Script de compilación Out-of-tree Kernel Module
├── wifi_analyzer/
│   ├── __init__.py
│   ├── scanner.py              # Escáner asíncrono e interfaz iw/nmcli/Intel FFT
│   ├── rf_math.py              # Modelo espectral Gaussiana / OFDM / Ruido Térmico
│   ├── sensing.py              # Motor Wi-Fi Sensing, STFT Doppler, Filtro MTI y Lector CSI
│   └── gui.py                  # UI PyQt6 + PyQtGraph en 2 Pestañas
├── requirements.txt            # Dependencias de Python
├── LICENSE                     # Licencia MIT
└── README.md                   # Documentación del proyecto
```

---

## 📄 Licencia

Este proyecto está bajo la Licencia **MIT**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
