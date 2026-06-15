"""
Siemens IE CNC OPC UA Server

Simulates the OPC UA server that Siemens Industrial Edge would expose via its
OPC UA Connector app when connected to a SINUMERIK CNC or S7 PLC.

Information model namespace: http://siemens.com/ie/cnc/demo/ (ns=2 at runtime)
Aligned with OPC 40501 (OPC UA for CNC Systems companion specification).

Node IDs use explicit string identifiers so AIO AssetEndpointProfile/Asset
YAML can reference them directly (e.g. ns=2;s=CNC-001.Channel.SpindleSpeed_RPM).

Usage:
    pip install -r requirements.txt
    python simulate_cnc_opcua.py

Environment variables:
    OPCUA_PORT            Server port            (default: 4840)
    MACHINE_ID            Machine identifier     (default: CNC-001)
    DEMO_MODE             Enable fault cycle     (default: false)
    DEMO_CYCLE_MINUTES    Fault cycle length     (default: 10)
    PUBLISH_INTERVAL      Seconds between writes (default: 1)
"""

import asyncio
import logging
import os
import random
import time

from asyncua import Server, ua

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

OPCUA_PORT         = int(os.environ.get("OPCUA_PORT", 4840))
MACHINE_ID         = os.environ.get("MACHINE_ID", "CNC-001")
DEMO_MODE          = os.environ.get("DEMO_MODE", "false").lower() == "true"
DEMO_CYCLE_MINUTES = float(os.environ.get("DEMO_CYCLE_MINUTES", "10"))
PUBLISH_INTERVAL   = float(os.environ.get("PUBLISH_INTERVAL", "1"))

NAMESPACE_URI = "http://siemens.com/ie/cnc/demo/"

# Demo phase boundaries (fraction of one cycle duration)
_NORMAL_END    = 0.40
_DEGRADING_END = 0.70
_FAULT_END     = 0.83


def _phase(elapsed: float) -> str:
    t = (elapsed % (DEMO_CYCLE_MINUTES * 60)) / (DEMO_CYCLE_MINUTES * 60)
    if t < _NORMAL_END:    return "NORMAL"
    if t < _DEGRADING_END: return "DEGRADING"
    if t < _FAULT_END:     return "FAULT"
    return "RECOVERING"


def _values(phase: str, part_count: int) -> dict:
    g = random.gauss
    if phase == "NORMAL":
        return dict(
            SpindleSpeed_RPM  = max(0.0, g(1450, 15)),
            FeedRate_mm_min   = max(0.0, g(500, 10)),
            ToolTemperature_C = max(20.0, g(45, 3)),
            OEE_Pct           = min(100.0, max(0.0, g(88, 2))),
            FaultCode         = 0,
            RunningStatus     = True,
            PartCount         = part_count,
            ProgramName       = "O0001_SHAFT",
            ProgramNumber     = 1,
        )
    if phase == "DEGRADING":
        return dict(
            SpindleSpeed_RPM  = max(0.0, g(1180, 50)),
            FeedRate_mm_min   = max(0.0, g(370, 25)),
            ToolTemperature_C = max(20.0, g(74, 6)),
            OEE_Pct           = min(100.0, max(0.0, g(60, 5))),
            FaultCode         = 0,
            RunningStatus     = True,
            PartCount         = part_count,
            ProgramName       = "O0001_SHAFT",
            ProgramNumber     = 1,
        )
    if phase == "FAULT":
        return dict(
            SpindleSpeed_RPM  = 0.0,
            FeedRate_mm_min   = 0.0,
            ToolTemperature_C = max(20.0, g(96, 2)),
            OEE_Pct           = 0.0,
            FaultCode         = 101,   # 101 = Spindle overtemperature
            RunningStatus     = False,
            PartCount         = part_count,
            ProgramName       = "O0001_SHAFT",
            ProgramNumber     = 1,
        )
    # RECOVERING
    new_parts = part_count + random.randint(0, 1)
    return dict(
        SpindleSpeed_RPM  = max(0.0, g(820, 90)),
        FeedRate_mm_min   = max(0.0, g(210, 35)),
        ToolTemperature_C = max(20.0, g(56, 5)),
        OEE_Pct           = min(100.0, max(0.0, g(54, 7))),
        FaultCode         = 0,
        RunningStatus     = True,
        PartCount         = new_parts,
        ProgramName       = "O0001_SHAFT",
        ProgramNumber     = 1,
    )


async def run():
    server = Server()
    await server.init()
    server.set_endpoint(f"opc.tcp://0.0.0.0:{OPCUA_PORT}/siemens/ie/cnc/")
    server.set_server_name("Siemens IE CNC OPC UA Server")

    ns = await server.register_namespace(NAMESPACE_URI)
    log.info("Namespace '%s' = ns=%d", NAMESPACE_URI, ns)

    def nid(path: str) -> ua.NodeId:
        """Build a string NodeId in our namespace."""
        return ua.NodeId(path, ns, ua.NodeIdType.String)

    objects = server.nodes.objects

    # ── Machine (top-level object) ─────────────────────────────────────────
    machine = await objects.add_object(nid(MACHINE_ID), MACHINE_ID)

    # ── Channel (OPC 40501: CncChannelType) ───────────────────────────────
    channel = await machine.add_object(
        nid(f"{MACHINE_ID}.Channel"), "Channel"
    )

    n_spindle = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.SpindleSpeed_RPM"), "SpindleSpeed_RPM", 0.0
    )
    n_feed = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.FeedRate_mm_min"), "FeedRate_mm_min", 0.0
    )
    n_temp = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.ToolTemperature_C"), "ToolTemperature_C", 0.0
    )
    n_oee = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.OEE_Pct"), "OEE_Pct", 0.0
    )
    n_fault = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.FaultCode"), "FaultCode", ua.Int32(0)
    )
    n_running = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.RunningStatus"), "RunningStatus", False
    )
    n_parts = await channel.add_variable(
        nid(f"{MACHINE_ID}.Channel.PartCount"), "PartCount", ua.Int64(0)
    )

    # ── ActiveProgram (OPC 40501: CncProgramType) ─────────────────────────
    program = await machine.add_object(
        nid(f"{MACHINE_ID}.ActiveProgram"), "ActiveProgram"
    )
    n_prog_name = await program.add_variable(
        nid(f"{MACHINE_ID}.ActiveProgram.Name"), "Name", "O0001_SHAFT"
    )
    n_prog_num = await program.add_variable(
        nid(f"{MACHINE_ID}.ActiveProgram.Number"), "Number", ua.Int32(1)
    )

    # ── DemoPhase (observability helper — not in OPC 40501) ───────────────
    n_demo_phase = await machine.add_variable(
        nid(f"{MACHINE_ID}.DemoPhase"), "DemoPhase", "NORMAL"
    )

    for node in [
        n_spindle, n_feed, n_temp, n_oee, n_fault,
        n_running, n_parts, n_prog_name, n_prog_num, n_demo_phase,
    ]:
        await node.set_writable()

    log.info(
        "OPC UA server ready  opc.tcp://0.0.0.0:%d/siemens/ie/cnc/", OPCUA_PORT
    )
    log.info("Machine: %s  |  Demo mode: %s  |  Cycle: %.0f min",
             MACHINE_ID, DEMO_MODE, DEMO_CYCLE_MINUTES)
    log.info("")
    log.info("Key node IDs (use these in AIO Asset YAML):")
    log.info("  ns=%d;s=%s.Channel.SpindleSpeed_RPM", ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.FeedRate_mm_min",  ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.ToolTemperature_C", ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.OEE_Pct",          ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.FaultCode",         ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.RunningStatus",     ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.Channel.PartCount",         ns, MACHINE_ID)
    log.info("  ns=%d;s=%s.DemoPhase",                 ns, MACHINE_ID)

    start      = time.monotonic()
    part_count = 0

    async with server:
        while True:
            phase = _phase(time.monotonic() - start) if DEMO_MODE else "NORMAL"
            vals  = _values(phase, part_count)
            part_count = vals["PartCount"]

            await n_spindle.write_value(float(vals["SpindleSpeed_RPM"]))
            await n_feed.write_value(float(vals["FeedRate_mm_min"]))
            await n_temp.write_value(float(vals["ToolTemperature_C"]))
            await n_oee.write_value(float(vals["OEE_Pct"]))
            await n_fault.write_value(ua.Int32(vals["FaultCode"]))
            await n_running.write_value(bool(vals["RunningStatus"]))
            await n_parts.write_value(ua.Int64(vals["PartCount"]))
            await n_prog_name.write_value(str(vals["ProgramName"]))
            await n_prog_num.write_value(ua.Int32(vals["ProgramNumber"]))
            await n_demo_phase.write_value(phase)

            log.info(
                "[%s] %-10s  spindle=%6.0f rpm  temp=%5.1f°C"
                "  OEE=%5.1f%%  fault=%d  parts=%d",
                MACHINE_ID, phase,
                vals["SpindleSpeed_RPM"], vals["ToolTemperature_C"],
                vals["OEE_Pct"], vals["FaultCode"], part_count,
            )

            await asyncio.sleep(PUBLISH_INTERVAL)


if __name__ == "__main__":
    asyncio.run(run())
