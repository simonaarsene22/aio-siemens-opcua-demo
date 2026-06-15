#!/bin/bash
# ============================================================
# Step 6: Verify the full stack
# ============================================================
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/config/variables.env"

echo "=== AIO health check ==="
az iot ops check

echo ""
echo "=== OPC UA simulator ==="
if pgrep -f "simulate_cnc_opcua.py" > /dev/null 2>&1; then
  echo "Running (PID: $(pgrep -f simulate_cnc_opcua.py))"
  echo "Last log lines:"
  tail -5 /tmp/cnc-opcua-simulator.log 2>/dev/null || echo "(log not found)"
else
  echo "[WARNING] OPC UA simulator is not running. Start with:"
  echo "  cd simulator && python simulate_cnc_opcua.py"
fi

echo ""
echo "=== AssetEndpointProfile ==="
kubectl get assetendpointprofile -n azure-iot-operations 2>/dev/null || echo "(not found)"

echo ""
echo "=== Asset ==="
kubectl get asset -n azure-iot-operations 2>/dev/null || echo "(not found)"

echo ""
echo "=== DataflowEndpoint ==="
kubectl get dataflowendpoint -n azure-iot-operations

echo ""
echo "=== Dataflow ==="
kubectl get dataflow -n azure-iot-operations 2>/dev/null || echo "(not found)"

echo ""
echo "=== Arc connectivity ==="
az connectedk8s show \
  -n "$CLUSTER_NAME" \
  -g "$RESOURCE_GROUP" \
  --query "{name:name, status:connectivityStatus}" -o table

echo ""
echo "=== Event Hub metrics (last hour) ==="
az monitor metrics list \
  --resource "/subscriptions/$SUBSCRIPTION_ID/resourceGroups/$RESOURCE_GROUP/providers/Microsoft.EventHub/namespaces/$EH_NAMESPACE" \
  --metric "IncomingMessages" \
  --interval PT1M \
  --query "value[0].timeseries[0].data[-5:]" \
  -o table 2>/dev/null || echo "(run 'az monitor' manually if this fails)"

echo ""
echo "================================================================"
echo "Verify data in Fabric KQL:"
echo "  CncTelemetry | order by timestamp desc | take 10"
echo "================================================================"
