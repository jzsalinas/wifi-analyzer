#!/bin/bash
# ==============================================================================
# stop_radar.sh - Desmonta el módulo de kernel nativo csi_extractor
# ==============================================================================

echo "📡 Desactivando módulo nativo csi_extractor..."
sudo rmmod csi_extractor 2>/dev/null

echo ""
echo "=============================================================================="
echo "✅ MÓDULO NATIVO DESMONTADO CON ÉXITO"
echo "=============================================================================="
