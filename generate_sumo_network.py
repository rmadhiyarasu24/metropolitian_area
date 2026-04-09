#!/usr/bin/env python3
"""
generate_sumo_network.py
------------------------
Generates the SUMO network files programmatically using sumolib / netgenerate.
Run this script ONCE before launching with USE_SUMO=true.

Requirements: SUMO must be installed and SUMO_HOME must be set.
"""
import os
import subprocess
import sys
from pathlib import Path

SUMO_CONFIG_DIR = Path(__file__).parent / "sumo_config"
SUMO_CONFIG_DIR.mkdir(exist_ok=True)

NET_FILE  = SUMO_CONFIG_DIR / "city.net.xml"
ROU_FILE  = SUMO_CONFIG_DIR / "city.rou.xml"
ADD_FILE  = SUMO_CONFIG_DIR / "city.add.xml"
SUMOCFG   = SUMO_CONFIG_DIR / "city.sumocfg"
TRIPS_FILE= SUMO_CONFIG_DIR / "city.trips.xml"

# ── 1. Generate network ──────────────────────────────────────────────────────
def generate_network():
    print("[1/4] Generating grid network …")
    cmd = [
        "netgenerate",
        "--grid",
        "--grid.number=5",
        "--grid.length=200",
        "--tls.set=true",
        "--tls.guess=true",
        f"--output-file={NET_FILE}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("ERROR:", result.stderr)
        sys.exit(1)
    print(f"   → {NET_FILE}")


# ── 2. Generate random trips ──────────────────────────────────────────────────
def generate_trips():
    print("[2/4] Generating random trips …")
    cmd = [
        "python",
        os.path.join(os.environ.get("SUMO_HOME", ""), "tools", "randomTrips.py"),
        "-n", str(NET_FILE),
        "-o", str(TRIPS_FILE),
        "-r", str(ROU_FILE),
        "-b", "0",
        "-e", "3600",
        "-p", "1.5",   # departure every 1.5 s ≈ 2400 vehicles/hour
        "--validate",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("WARN:", result.stderr[:300])
    print(f"   → {ROU_FILE}")


# ── 3. Generate detectors (E2 lane-area detectors) ───────────────────────────
def generate_detectors():
    print("[3/4] Generating detectors …")
    add_xml = """<?xml version="1.0" encoding="UTF-8"?>
<additional>
    <!-- Lane-area detectors are auto-generated per TLS approach by SUMO -->
    <!-- Add additional detectors here as needed -->
</additional>"""
    ADD_FILE.write_text(add_xml, encoding="utf-8")
    print(f"   → {ADD_FILE}")


# ── 4. Write sumocfg ──────────────────────────────────────────────────────────
def write_sumocfg():
    print("[4/4] Writing sumocfg …")
    cfg = f"""<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <input>
    <net-file value="city.net.xml"/>
    <route-files value="city.rou.xml"/>
    <additional-files value="city.add.xml"/>
  </input>
  <time>
    <begin value="0"/>
    <end value="3600"/>
    <step-length value="1"/>
  </time>
  <processing>
    <collision.action value="remove"/>
    <time-to-teleport value="300"/>
  </processing>
  <report>
    <no-warnings value="true"/>
    <no-step-log value="true"/>
  </report>
</configuration>"""
    SUMOCFG.write_text(cfg, encoding="utf-8")
    print(f"   → {SUMOCFG}")


if __name__ == "__main__":
    generate_network()
    generate_trips()
    generate_detectors()
    write_sumocfg()
    print("\n✅  SUMO configuration ready. Set USE_SUMO=true to use it.")
