"""
Global configuration for the Digital Twin Transportation System.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
SUMO_CONFIG_DIR = BASE_DIR.parent / "sumo_config"

# ─── SUMO ───────────────────────────────────────────────────────────────────
SUMO_BINARY = os.getenv("SUMO_BINARY", "sumo")          # Use "sumo-gui" for visual
SUMO_CONFIG_FILE = str(SUMO_CONFIG_DIR / "city.sumocfg")
USE_SUMO = os.getenv("USE_SUMO", "false").lower() == "true"  # False = pure-Python sim

# ─── Simulation ──────────────────────────────────────────────────────────────
SIM_STEP_SECONDS = 1.0          # Real seconds per simulation tick
MAX_SIM_STEPS    = 3600         # 1 simulated hour per episode
WARMUP_STEPS     = 120          # Steps before RL agent starts acting
GRID_ROWS        = 5            # City grid rows
GRID_COLS        = 5            # City grid columns
BLOCK_LENGTH_M   = 200          # Metres per city block

# Traffic signal phases (seconds)
MIN_GREEN_TIME = 10
MAX_GREEN_TIME = 60
DEFAULT_GREEN  = 30
DEFAULT_YELLOW = 4

# ─── RL Agent ────────────────────────────────────────────────────────────────
RL_ALGORITHM     = os.getenv("RL_ALGO", "PPO")   # "PPO" | "DQN"
TOTAL_TIMESTEPS  = int(os.getenv("RL_TIMESTEPS", 200_000))
MODEL_SAVE_PATH  = str(BASE_DIR / "rl" / "saved_models" / "agent")
LOG_DIR          = str(BASE_DIR / "rl" / "logs")

# ─── FastAPI ─────────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 8000
WS_BROADCAST_HZ = 4            # WebSocket state pushes per second

# ─── Emission model (COPERT lite) ────────────────────────────────────────────
# g CO₂ per vehicle per second at idle vs moving (simplified)
EMISSION_IDLE_G_S    = 2.6
EMISSION_MOVING_G_S  = 1.1
