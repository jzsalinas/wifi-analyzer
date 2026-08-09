#!/bin/bash
# ==============================================================================
# start_radar.sh - Activa el modo de Radar Pasivo Wi-Fi CSI (Módulo Kernel Nativo)
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "🚀 Compilando y cargando módulo nativo de Kernel para Linux $(uname -r)..."

cd "$SCRIPT_DIR/kernel_module" || exit 1
make

if [ -f "$SCRIPT_DIR/MOK.priv" ] && [ -f "$SCRIPT_DIR/MOK.der" ]; then
    echo "🔑 Firmando csi_extractor.ko con nuestra clave MOK local..."
    /usr/src/linux-headers-$(uname -r)/scripts/sign-file sha256 "$SCRIPT_DIR/MOK.priv" "$SCRIPT_DIR/MOK.der" csi_extractor.ko
fi

echo "⚡ Cargando módulo csi_extractor.ko en el kernel..."
sudo rmmod csi_extractor 2>/dev/null || true
sudo insmod csi_extractor.ko

echo ""
if [ -f /proc/iwlwifi_csi ]; then
    echo "=============================================================================="
    echo "✅ MÓDULO DE KERNEL NATIVO ACTIVO EN /proc/iwlwifi_csi"
    echo "   • Abre nuestra aplicación y selecciona: '⚡ Módulo Nativo Kernel (/proc/iwlwifi_csi)'"
    echo "   • Para desactivar ejecuta: ./stop_radar.sh"
    echo "=============================================================================="
else
    echo "=============================================================================="
    echo "❌ ERROR: No se pudo insertar el módulo csi_extractor.ko en el kernel."
    echo "🔒 Causa: Secure Boot (UEFI) está ACTIVO en la BIOS de tu laptop."
    echo "   Linux rechaza insertar módulos .ko no firmados ('Key was rejected by service')."
    echo ""
    echo "💡 ¡NO TE PREOCUPES! Puedes usar Hardware Real sin este script:"
    echo "   Abre la app con: sudo ./venv/bin/python main.py"
    echo "   La aplicación leerá tu antena Intel AX201 directamente en espacio de usuario."
    echo "=============================================================================="
    exit 1
fi
