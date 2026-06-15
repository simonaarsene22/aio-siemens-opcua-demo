# AIO + Siemens IE OPC UA — Standalone Demo

A standalone, hardware-free reference implementation of the **Siemens
Industrial Edge → Azure IoT Operations → Microsoft Fabric** pipeline. The
demo uses a simulated OPC UA server that exposes a CNC machine information
model aligned with **OPC 40501** (OPC UA for CNC Systems), replacing the
physical Siemens IE IPC and PLC required in a production setup.

---

## Architecture

```
  EDGE  (K3s cluster)
  +------------------------------------------------------------------------+
  |                                                                        |
  |  +----------------------------------+   +---------------------------+  |
  |  |  OPC UA CNC Simulator            |   |  Azure IoT Operations     |  |
  |  |  simulate_cnc_opcua.py           |   |                           |  |
  |  |                                  |   |  OPC UA Connector         |  |
  |  |  Namespace:                      |   |  reads ns=2 nodes via     |  |
  |  |  http://siemens.com/ie/cnc/demo/ |   |  AssetEndpointProfile     |  |
  |  |                                  |   |                           |  |
  |  |  CNC-001 (CNCMachineType)        |   |  Asset (ADR)              |  |
  |  |  ├── Channel                     |   |  node IDs → named         |  |
  |  |  │   ├── SpindleSpeed_RPM        |   |  MQTT datapoints          |  |
  |  |  │   ├── FeedRate_mm_min         |   |                           |  |
  |  |  │   ├── ToolTemperature_C       |   |  MQTT Broker              |  |
  |  |  │   ├── OEE_Pct                 |   |  topic: aio/data/         |  |
  |  |  │   ├── FaultCode               |   |   siemens-ie-cnc/...      |  |
  |  |  │   ├── RunningStatus           |   |                           |  |
  |  |  │   └── PartCount               |   |  Dataflow Engine          |  |
  |  |  └── ActiveProgram               |   |  MQTT → Kafka/TLS         |  |
  |  +----------+---OPC UA TCP 4840-----+   +-------------+-------------+  |
  |             |                                         |                 |
  |             +----subscribes to nodes-----------------+                 |
  +--------------------------------------------------------------------------+
                                          |
                                          | Kafka / TLS
                                          v
  AZURE CLOUD
  +------------------------------------------------------------------------+
  |                                                                        |
  |  +------------------------------+   +-------------------------------+  |
  |  |  Azure Event Hub             |   |  Microsoft Fabric             |  |
  |  |  cnc-telemetry               +-->+  Eventstream                  |  |
  |  |                              |   |      |                        |  |
  |  +------------------------------+   |      v                        |  |
  |                                     |  KQL Database                 |  |
  |                                     |  CncTelemetry table           |  |
  |                                     |      |                        |  |
  |                                     |      v                        |  |
  |                                     |  Real-Time Dashboard          |  |
  |                                     +----------+--------------------+  |
  |                                                |                        |
  |                   +----------------------------+                        |
  |                   |                            |                        |
  |  +----------------+--------+   +--------------+------------------+     |
  |  |  Data Activator (Fabric)|   |  Python Agent                   |     |
  |  |  Threshold alerts       |   |  Azure OpenAI + KQL tools       |     |
  |  |  → Teams / email / PA   |   |  Conversational reasoning       |     |
  |  +-------------------------+   +---------------------------------+     |
  +------------------------------------------------------------------------+
```

---

## What's different from a basic IE demo

Most AIO demos bypass OPC UA by having the simulator send directly to Event
Hub via SDK. This demo takes the production path:

| | Basic Event Hub demo | This demo |
|---|---|---|
| **Simulator output** | JSON to Event Hub SDK | OPC UA server on TCP 4840 |
| **Information model** | None — raw JSON fields | NodeSet2 (OPC 40501-aligned) |
| **AIO role** | Forwards data from MQTT → EH | Reads OPC UA, maps nodes to MQTT, forwards to EH |
| **ADR assets** | Not used | Asset with named datapoints from NodeSet2 |
| **Real hardware swap** | Needs code changes | Change endpoint IP + node IDs in YAML |

The NodeSet2 in `nodesets/cnc-information-model.xml` defines the same object
types that TIA Portal exports from an S7 PLC project or that SINUMERIK Operate
exposes natively on a CNC machine.

---

## What's included

| Component | Description |
|---|---|
| `simulator/` | Python OPC UA server (asyncua) with OPC 40501-aligned information model |
| `nodesets/` | NodeSet2 XML defining `CNCMachineType`, `ChannelType`, `NCProgramType` |
| `k8s/` | AIO manifests: AssetEndpointProfile, Asset, DataflowEndpoint, Dataflow |
| `scripts/` | Numbered bash scripts — run in order to stand up the full stack |
| `config/` | Variables template — fill in once, sourced by every script |
| `agent/` | Python agent: Azure OpenAI reasoning over Fabric KQL telemetry |
| `docs/` | Information model explainer, Fabric setup, agent guide |

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Windows 11 + WSL2 (Ubuntu 22.04+) **or** Linux VM | All scripts run on Linux |
| 16 GB RAM, 4 vCPU | AIO deploys ~40 pods |
| Azure CLI (`az`) | [Install guide](https://learn.microsoft.com/cli/azure/install-azure-cli) |
| `kubectl` | `az aks install-cli` or `sudo apt-get install kubectl` |
| Python 3.9+ with `asyncua` | `pip install asyncua` |
| Azure subscription | Contributor + User Access Administrator role |
| Microsoft Fabric capacity | F2 or higher; free trial works |

---

## Quick start

### 1 — Clone and configure

```bash
git clone https://github.com/simonaarsene22/aio-siemens-opcua-demo.git
cd aio-siemens-opcua-demo

cp config/variables.env.template config/variables.env
# Edit config/variables.env — fill in SUBSCRIPTION_ID, STORAGE_ACCOUNT, EH_NAMESPACE
source config/variables.env
```

### 2 — Install K3s

```bash
bash scripts/01-install-k3s.sh
```

Verify: `kubectl get nodes` → node should be `Ready`.

### 3 — Connect to Azure Arc

```bash
az login
bash scripts/02-arc-connect.sh
```

### 4 — Deploy Azure IoT Operations

```bash
bash scripts/03-aio-deploy.sh
```

Takes **10–15 minutes**. AIO deploys ~40 pods.

Verify: `az iot ops check`

### 5 — Create Event Hub

```bash
bash scripts/04-eventhub-setup.sh
```

Creates the `cnc-telemetry` Event Hub and assigns AIO's managed identity the
**Data Sender** role. No connection string needed in the simulator — AIO
connects to Event Hub using its managed identity.

### 6 — Start the OPC UA simulator and apply manifests

```bash
cd simulator && pip install -r requirements.txt && cd ..
bash scripts/05-apply-k8s.sh
```

This script:
1. Detects the K3s node IP
2. Starts the OPC UA simulator in the background (`opc.tcp://0.0.0.0:4840`)
3. Applies the AssetEndpointProfile (with the detected node IP)
4. Applies the Asset definition (CNC information model → MQTT datapoints)
5. Applies the Event Hub DataflowEndpoint and Dataflow

**What to watch:**

```bash
# OPC UA simulator (values updating every second):
tail -f /tmp/cnc-opcua-simulator.log

# AIO OPC UA Connector connecting to the server:
kubectl logs -n azure-iot-operations \
  $(kubectl get pods -n azure-iot-operations -l app=aio-opc-ua-broker -o name | head -1) \
  --follow
```

### 7 — Set up Microsoft Fabric

Follow [docs/fabric-setup.md](docs/fabric-setup.md) to:
- Create a Fabric Eventhouse and `CncTelemetry` KQL table
- Connect an Eventstream from Event Hub to the table

### 8 — Verify end-to-end

```bash
bash scripts/06-verify.sh
```

In the Fabric KQL editor:
```kql
CncTelemetry
| order by timestamp desc
| take 10
```

Rows should appear within ~30 seconds of the simulator starting.

### 9 — (Optional) Run the AI agent

```bash
cd agent && pip install -r requirements.txt

export KUSTO_CLUSTER="https://<eventhouse>.<workspace-id>.kusto.fabric.microsoft.com"
export KUSTO_DATABASE="DemoDatabase"
export AZURE_OPENAI_ENDPOINT="https://<your-resource>.openai.azure.com"
export AZURE_OPENAI_API_KEY="<your-key>"

python agent.py "What is the current machine status and are there any active faults?"
```

See [docs/agents.md](docs/agents.md) for full setup.

---

## Demo mode — fault cycle walkthrough

Run the simulator with `DEMO_MODE=true` (the default in script 05) to cycle
through a scripted fault scenario:

```bash
DEMO_MODE=true DEMO_CYCLE_MINUTES=10 python simulator/simulate_cnc_opcua.py
```

| Phase | Duration | What to show |
|---|---|---|
| **Normal** | 0–4 min | Stable OEE ~88%, spindle 1450 rpm, tool temp ~45°C |
| **Degrading** | 4–7 min | OEE dropping, temp rising toward 75°C, speed unstable |
| **Fault** | 7–8.3 min | Machine stopped, FaultCode=101 (spindle overtemp), temp ~96°C |
| **Recovering** | 8.3–10 min | Restart sequence, metrics climbing back to baseline |

KQL queries to run during the demo:

```kql
// Live OEE trend coloured by phase
CncTelemetry
| where timestamp > ago(15m)
| summarize avg(OEE_Pct) by bin(timestamp, 30s), DemoPhase
| render timechart

// Temperature rise into the fault
CncTelemetry
| where timestamp > ago(15m)
| project timestamp, ToolTemperature_C, DemoPhase
| render timechart

// Fault events
CncTelemetry
| where FaultCode != 0
| project timestamp, FaultCode, ToolTemperature_C, OEE_Pct
| order by timestamp desc
```

---

## Connecting real Siemens hardware

To replace the simulator with an actual Siemens IE IPC:

1. **Deploy the OPC UA Connector app** on Siemens IE Management System
2. **Configure S7 Connector** to read from the PLC; OPC UA Connector exposes
   those tags externally
3. **Export the NodeSet2** from TIA Portal:
   `Project → OPC UA → Export server interface`
4. **Update `asset-endpoint-ie-cnc.yaml`** with the IE IPC's IP address
5. **Update `asset-ie-cnc.yaml`** with the node IDs from the exported NodeSet2
6. **Update `nodesets/cnc-information-model.xml`** with the exported file

Everything else (scripts, dataflow, Event Hub, Fabric) is identical.

---

## Repository layout

```
aio-siemens-opcua-demo/
├── README.md
├── .gitignore
├── config/
│   └── variables.env.template      ← copy to variables.env and fill in
├── scripts/
│   ├── 01-install-k3s.sh           ← K3s installation
│   ├── 02-arc-connect.sh           ← Azure Arc connection
│   ├── 03-aio-deploy.sh            ← AIO deployment (10-15 min)
│   ├── 04-eventhub-setup.sh        ← Event Hub + RBAC
│   ├── 05-apply-k8s.sh             ← Start simulator, apply k8s manifests
│   └── 06-verify.sh                ← Full stack health check
├── nodesets/
│   └── cnc-information-model.xml   ← OPC UA NodeSet2 (OPC 40501-aligned)
├── k8s/
│   ├── asset-endpoint-ie-cnc.yaml  ← AssetEndpointProfile (OPC UA endpoint)
│   ├── asset-ie-cnc.yaml           ← Asset (node IDs → MQTT datapoints)
│   ├── dataflow-endpoint-eh.yaml   ← Event Hub Kafka endpoint
│   └── dataflow-ie-cnc-to-eh.yaml  ← Dataflow (MQTT → Event Hub)
├── simulator/
│   ├── simulate_cnc_opcua.py       ← OPC UA server (asyncua, port 4840)
│   └── requirements.txt
├── agent/
│   ├── agent.py                    ← Azure OpenAI agent with KQL tools
│   └── requirements.txt
└── docs/
    ├── information-model.md        ← NodeSet2, OPC 40501, AIO mapping
    ├── fabric-setup.md             ← Fabric Eventstream + KQL setup
    └── agents.md                   ← Data Activator + Python agent setup
```

---

## Troubleshooting

**OPC UA simulator fails to start**
```bash
cd simulator && pip install asyncua && python simulate_cnc_opcua.py
# If port 4840 is already in use:
lsof -i :4840
```

**AIO can't reach the OPC UA server**
```bash
# Check the node IP was substituted correctly:
kubectl get assetendpointprofile siemens-ie-cnc-endpoint \
  -n azure-iot-operations -o yaml | grep targetAddress

# Test connectivity from within the cluster:
kubectl run test --rm -it --image=busybox --restart=Never -- \
  nc -zv <NODE_IP> 4840
```

**Asset shows no data on MQTT**
```bash
# Check the OPC UA Connector logs for the session establishment:
kubectl logs -n azure-iot-operations \
  $(kubectl get pods -n azure-iot-operations -l app=aio-opc-ua-broker -o name | head -1) \
  | grep -E "session|connect|CNC-001"

# Verify node IDs match:
# The simulator prints them at startup — look for "Key node IDs"
tail -30 /tmp/cnc-opcua-simulator.log
```

**No data in Fabric KQL table**
1. Confirm `tail -f /tmp/cnc-opcua-simulator.log` shows values updating
2. Check the Eventstream is in **Running** state in Fabric portal
3. Verify `Azure Event Hubs Data Receiver` role on the Fabric managed identity
   (see [docs/fabric-setup.md](docs/fabric-setup.md))
4. Check Event Hub incoming message count in Azure Portal metrics

**Arc shows "Offline"**
```bash
kubectl logs -n azure-arc \
  $(kubectl get pods -n azure-arc -l app=clusterconnect-agent -o name | head -1) \
  --tail=20
# Expected: "successfully sent heartbeat"
```

---

## License

MIT
