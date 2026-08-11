#!/bin/bash
set -e

echo "[1/4] Descargando e instalando arduino-cli..."
curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | sh

export PATH=$PATH:./bin

echo "[2/4] Configurando core de ESP32 de Espressif..."
arduino-cli config init --overwrite
arduino-cli config set board_manager.additional_urls https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32

echo "[3/4] Compilando firmware CSI para ESP32-S3..."
arduino-cli compile --fqbn esp32:esp32:esp32s3 firmware/esp32_csi

echo "[4/4] Flasheando el microcontrolador en /dev/ttyACM0..."
# Damos permisos temporales al puerto para que arduino-cli pueda flashear sin sudo
# (sudo hace que arduino-cli busque las librerías en /root/ en lugar de tu usuario)
sudo chmod 666 /dev/ttyACM0
arduino-cli upload -p /dev/ttyACM0 --fqbn esp32:esp32:esp32s3 firmware/esp32_csi

echo "¡Flasheo completado con éxito!"
