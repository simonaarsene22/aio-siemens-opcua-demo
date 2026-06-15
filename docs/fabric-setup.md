# Microsoft Fabric Setup

This guide sets up the Fabric Eventstream and KQL Database that receive CNC
telemetry forwarded by the AIO Dataflow from Event Hub.

---

## 1. Create a Fabric workspace

1. Open [app.fabric.microsoft.com](https://app.fabric.microsoft.com)
2. Click **Workspaces** → **New workspace**
3. Name it (e.g. `AIO-Siemens-OpcUA-Demo`) and assign a Fabric capacity (F2+ or trial)

---

## 2. Create the KQL Database

1. In your workspace, click **New** → **Eventhouse**
2. Name it (e.g. `DemoEventhouse`)
3. Inside the Eventhouse, create a KQL database named `DemoDatabase`
4. Create the CNC telemetry table:

```kql
.create table CncTelemetry (
    timestamp:         datetime,
    device:            string,
    SpindleSpeed_RPM:  real,
    FeedRate_mm_min:   real,
    ToolTemperature_C: real,
    OEE_Pct:           real,
    FaultCode:         int,
    RunningStatus:     bool,
    PartCount:         long,
    DemoPhase:         string
)
```

> **Note:** This table schema matches the datapoints defined in
> `k8s/asset-ie-cnc.yaml`. Column names come from the Asset `name` fields,
> not the raw OPC UA node IDs — that's the value of the Asset definition layer.

---

## 3. Create the Eventstream

1. In your workspace, click **New** → **Eventstream**
2. Name it `cnc-eventstream`

### Add source: Azure Event Hubs

- **Event Hub namespace**: `<EH_NAMESPACE>.servicebus.windows.net`
- **Event Hub**: `cnc-telemetry`
- **Consumer group**: `$Default`
- **Authentication**: Shared Access Signature — use the RootManageSharedAccessKey
  connection string from the Azure Portal

### Add destination: KQL Database

- Select your Eventhouse and `DemoDatabase`
- Table: `CncTelemetry`
- Input format: **JSON**
- Map fields:

| Source field | Destination column | Type |
|---|---|---|
| `timestamp` | `timestamp` | datetime |
| `device` | `device` | string |
| `SpindleSpeed_RPM` | `SpindleSpeed_RPM` | real |
| `FeedRate_mm_min` | `FeedRate_mm_min` | real |
| `ToolTemperature_C` | `ToolTemperature_C` | real |
| `OEE_Pct` | `OEE_Pct` | real |
| `FaultCode` | `FaultCode` | int |
| `RunningStatus` | `RunningStatus` | bool |
| `PartCount` | `PartCount` | long |
| `DemoPhase` | `DemoPhase` | string |

---

## 4. Assign Fabric managed identity access to Event Hub

```bash
source config/variables.env

# Get the Fabric workspace managed identity object ID from:
# Azure Portal → Microsoft Fabric → your workspace → Settings → Managed Identity
FABRIC_IDENTITY_ID="<your-fabric-workspace-managed-identity-object-id>"

EH_NAMESPACE_ID=$(az eventhubs namespace show \
  --name "$EH_NAMESPACE" \
  --resource-group "$RESOURCE_GROUP" \
  --query id -o tsv)

az role assignment create \
  --assignee-object-id "$FABRIC_IDENTITY_ID" \
  --assignee-principal-type ServicePrincipal \
  --role "Azure Event Hubs Data Receiver" \
  --scope "$EH_NAMESPACE_ID"
```

---

## 5. Verify data is arriving

Run this in the Fabric KQL editor after the OPC UA simulator is running:

```kql
CncTelemetry
| order by timestamp desc
| take 10
```

---

## 6. Sample queries

**Current machine status:**
```kql
CncTelemetry
| summarize
    avg_oee   = avg(OEE_Pct),
    avg_temp  = avg(ToolTemperature_C),
    avg_speed = avg(SpindleSpeed_RPM),
    last_fault = max(FaultCode)
    by device, bin(timestamp, 1m)
| order by timestamp desc
```

**Fault events only:**
```kql
CncTelemetry
| where FaultCode != 0
| project timestamp, device, FaultCode, ToolTemperature_C, OEE_Pct, DemoPhase
| order by timestamp desc
```

**OEE trend by demo phase:**
```kql
CncTelemetry
| where timestamp > ago(30m)
| summarize avg(OEE_Pct) by bin(timestamp, 30s), DemoPhase
| render timechart
```

**Temperature rise during degrading phase:**
```kql
CncTelemetry
| where DemoPhase in ("DEGRADING", "FAULT")
  and timestamp > ago(30m)
| project timestamp, ToolTemperature_C, DemoPhase
| render timechart
```
