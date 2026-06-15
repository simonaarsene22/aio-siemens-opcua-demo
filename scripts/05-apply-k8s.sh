#!/bin/bash
# ============================================================
# Step 5: Start the OPC UA simulator and apply Kubernetes manifests
#
# Key steps:
#   1. Detect the K3s node IP (reachable from AIO pods)
#   2. Start the OPC UA simulator in the background
#   3. Wait for AIO OPC UA Connector to be ready
#   4. Apply AssetEndpointProfile (with NODE_IP substituted)
#   5. Apply Asset and Dataflow manifests
# ============================================================
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/config/variables.env"

# ── 1. Detect K3s node IP ────────────────────────────────────────────────────
NODE_IP=$(kubectl get node \
  -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')

if [ -z "$NODE_IP" ]; then
  echo "[ERROR] Could not determine K3s node IP. Is K3s running?"
  exit 1
fi
echo "=== K3s node IP: $NODE_IP ==="
echo "The OPC UA server will be reachable at opc.tcp://$NODE_IP:4840 from AIO pods."

# ── 2. Start OPC UA simulator (if not already running) ───────────────────────
if pgrep -f "simulate_cnc_opcua.py" > /dev/null 2>&1; then
  echo "=== OPC UA simulator already running ==="
else
  echo "=== Starting OPC UA CNC simulator in background ==="
  (cd "$REPO_DIR/simulator" && \
    DEMO_MODE=true \
    DEMO_CYCLE_MINUTES=10 \
    nohup python simulate_cnc_opcua.py > /tmp/cnc-opcua-simulator.log 2>&1 &)
  sleep 3

  if pgrep -f "simulate_cnc_opcua.py" > /dev/null 2>&1; then
    echo "Simulator started. Logs: tail -f /tmp/cnc-opcua-simulator.log"
  else
    echo "[ERROR] Simulator failed to start. Check:"
    echo "  cd $REPO_DIR/simulator && pip install -r requirements.txt"
    exit 1
  fi
fi

# ── 3. Wait for AIO OPC UA Connector ─────────────────────────────────────────
echo "=== Waiting for AIO OPC UA Connector to be ready ==="
kubectl wait pod \
  --for=condition=Ready \
  -l app=aio-opc-ua-broker \
  -n azure-iot-operations \
  --timeout=120s 2>/dev/null || \
kubectl wait pod \
  --for=condition=Ready \
  -l app.kubernetes.io/component=opcua \
  -n azure-iot-operations \
  --timeout=120s 2>/dev/null || \
echo "(OPC UA Connector pod selector differs by AIO version — continuing)"

# ── 4. Apply AssetEndpointProfile (NODE_IP substituted) ──────────────────────
echo "=== Applying AssetEndpointProfile (target: opc.tcp://$NODE_IP:4840) ==="
sed "s/<NODE_IP>/$NODE_IP/g" \
  "$REPO_DIR/k8s/asset-endpoint-ie-cnc.yaml" \
  | kubectl apply -f -

# ── 5. Apply Asset ────────────────────────────────────────────────────────────
echo "=== Applying Asset (CNC information model → MQTT datapoints) ==="
kubectl apply -f "$REPO_DIR/k8s/asset-ie-cnc.yaml"

# ── 6. Apply Event Hub DataflowEndpoint ──────────────────────────────────────
echo "=== Applying Event Hub DataflowEndpoint ==="
sed "s/<EH_NAMESPACE>/$EH_NAMESPACE/g" \
  "$REPO_DIR/k8s/dataflow-endpoint-eh.yaml" \
  | kubectl apply -f -

# ── 7. Apply Dataflow (MQTT → Event Hub) ─────────────────────────────────────
echo "=== Applying Dataflow (MQTT → Event Hub) ==="
kubectl apply -f "$REPO_DIR/k8s/dataflow-ie-cnc-to-eh.yaml"

echo ""
echo "=== Status ==="
kubectl get assetendpointprofile -n azure-iot-operations 2>/dev/null || true
kubectl get asset -n azure-iot-operations 2>/dev/null || true
kubectl get dataflowendpoint -n azure-iot-operations
kubectl get dataflow -n azure-iot-operations 2>/dev/null || true

echo ""
echo "================================================================"
echo "All manifests applied."
echo ""
echo "AIO is now connecting to the OPC UA server at opc.tcp://$NODE_IP:4840"
echo "Allow 30-60 seconds for the OPC UA Connector to establish the session."
echo ""
echo "Monitor OPC UA Connector:"
echo "  kubectl logs -n azure-iot-operations \\"
echo "    \$(kubectl get pods -n azure-iot-operations -l app=aio-opc-ua-broker -o name | head -1)"
echo ""
echo "OPC UA simulator logs:"
echo "  tail -f /tmp/cnc-opcua-simulator.log"
echo ""
echo "Run script 06 to verify the full stack."
echo "================================================================"
