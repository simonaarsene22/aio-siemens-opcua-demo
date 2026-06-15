# CNC Information Model — OPC UA and AIO

This document explains how the information model flows from the Siemens
Industrial Edge OPC UA server through to Azure IoT Operations and Fabric.

---

## What is an OPC UA information model?

An OPC UA information model defines *what a machine is* — not just which tags
it has, but what those tags mean: their types, units, relationships, and valid
ranges. It is expressed as a hierarchy of typed objects and variables in an
OPC UA namespace.

Instead of receiving `ns=2;i=1053 = 1427.3`, a consumer reads
`SpindleSpeed_RPM = 1427.3 rpm` — the semantic label is part of the model,
not something a downstream application has to look up or hardcode.

---

## OPC 40501: OPC UA for CNC Systems

OPC 40501 is the OPC Foundation companion specification for CNC machine tools.
It defines standard types for:

| OPC 40501 Type | What it models |
|---|---|
| `CncInterfaceType` | Root object — the machine |
| `CncChannelType` | One machining channel (feed, speed, program state) |
| `CncSpindleType` | Spindle (speed, load, direction) |
| `CncAxisType` | A linear or rotary axis (position, velocity, load) |
| `CncProgramType` | Active NC program (name, number, status) |
| `CncAlarmType` | Active alarm or fault |

**Siemens SINUMERIK Operate** ships a built-in OPC UA server that implements
the CncInterfaceType namespace out of the box. **TIA Portal** exports the
PLC's OPC UA namespace as a NodeSet2 XML file.

---

## This demo's information model

The file `nodesets/cnc-information-model.xml` defines a custom namespace:

```
http://siemens.com/ie/cnc/demo/
```

This is a simplified subset of OPC 40501, covering the nodes that a Siemens
IE OPC UA Connector app would typically expose for a CNC machine:

```
CNC-001  (CNCMachineType)
├── Channel  (ChannelType)
│   ├── SpindleSpeed_RPM      Double   rpm        OPC 40501: CncSpindleType/ActSpeed
│   ├── FeedRate_mm_min       Double   mm/min     OPC 40501: CncChannelType/ActFeedRate
│   ├── ToolTemperature_C     Double   °C         Siemens IE custom (not in base spec)
│   ├── OEE_Pct               Double   %          Siemens IE custom
│   ├── FaultCode             Int32    —          OPC 40501: CncAlarmType
│   ├── RunningStatus         Boolean  —          OPC 40501: CncChannelType/ChnStatus
│   └── PartCount             Int64    —          OPC 40501: CncChannelType/ActParts
└── ActiveProgram  (NCProgramType)
    ├── Name                  String              OPC 40501: CncProgramType
    └── Number                Int32
```

At runtime, the simulator registers this namespace as **ns=2** (the third
namespace, after the base OPC UA types at ns=0 and the server namespace at
ns=1). Node IDs use string identifiers:

```
ns=2;s=CNC-001.Channel.SpindleSpeed_RPM
ns=2;s=CNC-001.Channel.ToolTemperature_C
...
```

---

## How AIO consumes the information model

The connection between the NodeSet2 model and the AIO pipeline has three parts:

### 1. AssetEndpointProfile (`k8s/asset-endpoint-ie-cnc.yaml`)

Tells AIO's OPC UA Connector where the server lives:

```yaml
spec:
  targetAddress: opc.tcp://<NODE_IP>:4840/siemens/ie/cnc/
  endpointProfileType: Microsoft.OpcUa
  authentication:
    method: Anonymous
```

AIO connects, browses the namespace, and confirms the nodes exist.

### 2. Asset (`k8s/asset-ie-cnc.yaml`)

Maps OPC UA node IDs to named datapoints and assigns an MQTT topic:

```yaml
spec:
  datasets:
    - name: channel-telemetry
      topic:
        path: azure-iot-operations/data/siemens-ie-cnc/channel-telemetry
      dataPoints:
        - dataSource: "ns=2;s=CNC-001.Channel.SpindleSpeed_RPM"
          name: SpindleSpeed_RPM
        - dataSource: "ns=2;s=CNC-001.Channel.ToolTemperature_C"
          name: ToolTemperature_C
        ...
```

The Asset definition is stored in the **Azure Device Registry (ADR)**. It is
the bridge between the OPC UA information model and the AIO MQTT layer.

### 3. Dataflow (`k8s/dataflow-ie-cnc-to-eh.yaml`)

Reads from the MQTT topic and routes to Event Hub:

```yaml
operations:
  - operationType: Source
    sourceSettings:
      dataSources:
        - "azure-iot-operations/data/siemens-ie-cnc/channel-telemetry"
  - operationType: Destination
    destinationSettings:
      endpointRef: eventhub-endpoint
      dataDestination: cnc-telemetry
```

---

## What changes with real hardware

When connecting to an actual Siemens IE IPC + PLC, the only files that change
are the YAML manifests:

| File | Change |
|---|---|
| `asset-endpoint-ie-cnc.yaml` | `targetAddress` → IP of the IE OPC UA Connector app |
| `asset-ie-cnc.yaml` | `dataSource` node IDs from TIA Portal NodeSet2 export |
| `nodesets/cnc-information-model.xml` | Replace with TIA Portal / SINUMERIK Operate NodeSet2 |

The scripts, dataflow, Event Hub, and Fabric setup are identical.

---

## Production note: NodeSet2 import via Schema Registry

In a production setup, you would upload the NodeSet2 to the AIO Schema
Registry, enabling cross-site model governance:

```bash
az iot ops schema create \
  --registry "$SCHEMA_REGISTRY" \
  --resource-group "$RESOURCE_GROUP" \
  --name cnc-information-model \
  --format Delta \
  --file nodesets/cnc-information-model.xml
```

Schema Registry then acts as the authoritative source for what every CNC asset
exposes — changes to the model are tracked and versioned.

---

## Fault code reference

| FaultCode | Meaning | Typical cause |
|---|---|---|
| 0 | No fault | Normal operation |
| 101 | Spindle overtemperature | Tool temperature > 95°C |
| 102 | Feed axis overload | Excessive cutting force |
| 200 | Emergency stop | E-stop button or safety interlock |
