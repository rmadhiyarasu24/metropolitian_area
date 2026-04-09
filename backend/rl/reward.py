"""
Reward Function
---------------
Computes the scalar reward combining:
  • Commute efficiency  – penalises average waiting time
  • Congestion penalty  – penalises high vehicle queue density
  • Carbon emission penalty – penalises idle-heavy states
  • Throughput bonus    – rewards vehicles successfully crossing intersections
  • Emergency bonus     – rewards fast clearance of emergency corridors
"""
from __future__ import annotations
import numpy as np
from simulation.engine import SimSnapshot
from config import (
    EMISSION_IDLE_G_S, EMISSION_MOVING_G_S,
    SIM_STEP_SECONDS, MAX_SIM_STEPS,
)

# Weight hyper-parameters (tune to shift agent behaviour)
W_WAIT       =  1.0    # Per second of average waiting
W_CONGESTION =  0.5    # Per percent congestion
W_EMISSION   =  0.3    # Per gram CO₂
W_THROUGHPUT = -0.8    # Negative → bonus for higher throughput
MAX_REWARD   = 100.0   # Clip cap


def compute_reward(prev: SimSnapshot, curr: SimSnapshot) -> float:
    """
    Returns a reward scalar in range (-∞, 0] typically, scaled and clipped.
    Lower is worse; the agent maximises this.
    """
    # ── Waiting time penalty ─────────────────────────────────────────────────
    wait_penalty = W_WAIT * curr.avg_wait

    # ── Congestion: ratio of waiting vehicles to total vehicles ──────────────
    total_v   = max(1, len(curr.vehicles))
    waiting_v = sum(1 for v in curr.vehicles if v.speed < 0.5)
    cong_pct  = (waiting_v / total_v) * 100
    cong_penalty = W_CONGESTION * cong_pct

    # ── Emission delta ───────────────────────────────────────────────────────
    delta_em  = curr.total_emissions - prev.total_emissions
    em_penalty = W_EMISSION * delta_em

    # ── Throughput bonus ─────────────────────────────────────────────────────
    throughput_bonus = W_THROUGHPUT * curr.throughput   # negative W → bonus

    # ── Transit delay bonus ──────────────────────────────────────────────────
    avg_delay = np.mean([t.delay_s for t in curr.transit_data]) if curr.transit_data else 0
    transit_penalty = 0.2 * avg_delay

    raw = -(wait_penalty + cong_penalty + em_penalty + transit_penalty) + throughput_bonus
    return float(np.clip(raw, -MAX_REWARD, MAX_REWARD))


def info_dict(prev: SimSnapshot, curr: SimSnapshot, reward: float) -> dict:
    """Returns a human-readable breakdown of reward components (logged by SB3)."""
    total_v   = max(1, len(curr.vehicles))
    waiting_v = sum(1 for v in curr.vehicles if v.speed < 0.5)
    return {
        "reward":           round(reward, 4),
        "avg_wait_s":       curr.avg_wait,
        "congestion_pct":   round((waiting_v / total_v) * 100, 1),
        "delta_emissions_g":round(curr.total_emissions - prev.total_emissions, 2),
        "throughput":       curr.throughput,
        "transit_delay_s":  round(float(np.mean([t.delay_s for t in curr.transit_data])), 1)
                            if curr.transit_data else 0,
        "sim_step":         curr.step,
    }
