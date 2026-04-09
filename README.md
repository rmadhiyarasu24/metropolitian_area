# NOVA – Digital Twin Transportation Network

> High-fidelity metropolitan traffic simulation with a Reinforcement Learning agent that dynamically controls signals and routes to minimize commute time and carbon emissions.

---

## Architecture

```
NOVA/
├── backend/                  ← Python FastAPI + Simulation + RL
│   ├── main.py               ← FastAPI app, WebSocket broadcaster
│   ├── config.py             ← All configuration constants & env vars
│   ├── requirements.txt
│   ├── simulation/
│   │   ├── engine.py         ← Dual-mode: Pure-Python OR SUMO+TraCI
│   │   └── synthetic_data.py ← Camera / Transit / Rideshare feeds
│   ├── rl/
│   │   ├── environment.py    ← Gymnasium env  (state · action · reward)
│   │   ├── reward.py         ← Multi-objective reward function
│   │   └── agent.py          ← PPO / DQN via Stable-Baselines3
│   └── api/
│       ├── routes.py         ← REST endpoints
│       └── websocket.py      ← WebSocket broadcaster
│
├── sumo_config/              ← SUMO files (auto-generated)
├── generate_sumo_network.py  ← One-time SUMO file generator
│
└── frontend/                 ← React + Vite dashboard
    ├── src/
    │   ├── App.tsx
    │   ├── components/
    │   │   ├── CityMap.tsx           ← SVG traffic map
    │   │   ├── MetricsPanel.tsx      ← Recharts live metrics
    │   │   ├── TrafficLightStatus.tsx
    │   │   ├── LiveFeed.tsx          ← Transit & rideshare cards
    │   │   └── ActionLog.tsx         ← Live event log
    │   └── hooks/
    │       ├── useWebSocket.ts
    │       └── useNetwork.ts
    └── index.css             ← Full design system
```

---

## Quick Start (Pure-Python mode – no SUMO needed)

### 1. Backend
```powershell
cd NOVA
.\start_backend.bat
```
The FastAPI server will be available at **http://localhost:8000**

### 2. Frontend (separate terminal)
```powershell
.\start_frontend.bat
```
Open **http://localhost:5173** in your browser.

---

## SUMO Mode (Optional)

1. Install SUMO from https://sumo.dlr.de/docs/Downloads.php
2. Set the `SUMO_HOME` environment variable
3. Generate network files:
   ```powershell
   python generate_sumo_network.py
   ```
4. Launch with SUMO enabled:
   ```powershell
   $env:USE_SUMO = "true"
   $env:SUMO_BINARY = "sumo"   # or "sumo-gui" for the visual window
   .\start_backend.bat
   ```

---

## Environment Variables

| Variable         | Default | Description                                     |
|------------------|---------|-------------------------------------------------|
| `USE_SUMO`       | `false` | Enable SUMO+TraCI backend                       |
| `SUMO_BINARY`    | `sumo`  | SUMO executable (`sumo` or `sumo-gui`)          |
| `RL_ALGO`        | `PPO`   | RL algorithm (`PPO` or `DQN`)                   |
| `RL_TIMESTEPS`   | `200000`| Total training timesteps                        |

---

## REST API Reference

| Method | Endpoint            | Description                       |
|--------|---------------------|-----------------------------------|
| GET    | `/api/status`       | Server & simulation status        |
| GET    | `/api/network`      | Static road graph (nodes + edges) |
| GET    | `/api/snapshot`     | Latest simulation snapshot        |
| GET    | `/api/metrics`      | RL training metrics               |
| GET    | `/api/transit`      | Current transit vehicles          |
| GET    | `/api/rideshare`    | Current rideshare zones           |
| POST   | `/api/train/start`  | Start RL training (background)    |
| POST   | `/api/train/stop`   | Stop training                     |
| POST   | `/api/episode/start`| Start a new live episode          |

**WebSocket**: `ws://localhost:8000/ws`  
Pushed at 4 Hz with full simulation state.

---

## RL Environment

### State (per intersection)
- `queue_density` — road density from synthetic cameras (0–1)
- `avg_wait_norm` — normalised vehicle waiting time (0–1)
- `phase_elapsed_norm` — fraction of current green phase elapsed (0–1)
- `transit_delay_norm` — nearby transit delay normalised (0–1)
- `rideshare_demand` — zone pickup pressure (0–1)

### Action
Continuous vector of green-time adjustments per approach per intersection.  
Range [-1, 1] mapped to [10s, 60s].

### Reward
```
R = -(W_wait × avg_wait + W_cong × congestion% + W_emis × ΔCO₂ + W_transit × avg_delay)
    + W_throughput × throughput
```
Default weights: `W_wait=1.0, W_cong=0.5, W_emis=0.3, W_transit=0.2, W_throughput=0.8`

---

## Dashboard Features

| Panel | Content |
|-------|---------|
| **Map (centre)** | SVG city grid with colour-coded congestion roads, animated vehicle dots, transit rectangles, rideshare demand rings, adaptive signal colours |
| **Left sidebar** | Traffic signal status list, transit vehicle feed, rideshare zone cards, event log |
| **Right panel** | Live KPI tiles (wait, throughput, CO₂, reward), 4 real-time Recharts (wait, emissions, throughput, RL reward) |
| **Header** | Simulation time clock, connection status, Train Agent / New Episode buttons |
