#!/bin/bash
# ==============================================================================
# enroll_mok.sh - Enrola la clave MOK para autorizar el módulo Kernel en Secure Boot
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

echo "🔐 Re-compilando y firmando csi_extractor.ko con nuestra clave MOK local..."
cd kernel_module && make && cd ..
/usr/src/linux-headers-$(uname -r)/scripts/sign-file sha256 MOK.priv MOK.der kernel_module/csi_extractor.ko

echo ""
echo "🔑 Enrolando MOK.der en el registro UEFI Secure Boot..."
echo "👉 Escribe una contraseña fácil de recordar cuando te la solicite (ej. 12345678):"
echo ""

sudo mokutil --import MOK.der

echo ""
echo "=============================================================================="
echo "✅ REGISTRO MOK COMPLETADO"
echo "=============================================================================="
echo "PASO FINAL REQUERIDO:"
echo "1. Reinicia tu computadora."
echo "2. En la pantalla azul que aparecerá al encender ('Perform MOK management'):"
echo "   • Selecciona: Enroll MOK"
echo "   • Selecciona: Continue -> Yes"
echo "   • Ingresa la contraseña que acabas de escribir."
echo "   • Selecciona: Reboot."
echo "3. Al volver a iniciar Ubuntu, ejecuta: sudo ./start_radar.sh"
echo "=============================================================================="
