"""
RL Agent  – PPO / DQN Traffic Signal Controller
=================================================
Provides:
  • train()      – Offline training loop (blocking)
  • load()       – Load a saved checkpoint
  • predict()    – Single-step action inference (called by FastAPI)
  • run_episode() – Drive a full training episode and yield metrics
"""
from __future__ import annotations
import os
import logging
from pathlib import Path
from typing import Any, Dict, Generator, Optional

import numpy as np
from stable_baselines3 import PPO, DQN
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import SubprocVecEnv, DummyVecEnv
from stable_baselines3.common.callbacks import (
    CheckpointCallback,
    EvalCallback,
    BaseCallback,
)
from stable_baselines3.common.monitor import Monitor

from config import (
    RL_ALGORITHM, TOTAL_TIMESTEPS, MODEL_SAVE_PATH, LOG_DIR,
)
from rl.environment import UrbanTrafficEnv, ACTION_DIM as _ACTION_DIM

logger = logging.getLogger("rl.agent")
logging.basicConfig(level=logging.INFO)

# Re-export for convenience
ACTION_DIM = _ACTION_DIM

ALGORITHMS = {"PPO": PPO, "DQN": DQN}


# ── Callback: push metrics to a shared dict for the API ─────────────────────

class MetricsCallback(BaseCallback):
    """Stores the latest training metrics so the API can serve them live."""

    def __init__(self, metrics_store: dict, verbose: int = 0):
        super().__init__(verbose)
        self._store = metrics_store

    def _on_step(self) -> bool:
        if self.locals.get("infos"):
            info = self.locals["infos"][0]
            self._store.update(
                {
                    "timestep":       self.num_timesteps,
                    "avg_wait_s":     info.get("avg_wait_s", 0),
                    "congestion_pct": info.get("congestion_pct", 0),
                    "delta_emissions_g": info.get("delta_emissions_g", 0),
                    "throughput":     info.get("throughput", 0),
                    "transit_delay_s":info.get("transit_delay_s", 0),
                    "sim_step":       info.get("sim_step", 0),
                }
            )
        return True


# ── Agent wrapper ────────────────────────────────────────────────────────────

class TrafficAgent:
    """
    High-level wrapper around Stable-Baselines3 PPO / DQN.
    """

    def __init__(self, metrics_store: Optional[dict] = None):
        self._model: Optional[PPO | DQN] = None
        self._algo_cls = ALGORITHMS.get(RL_ALGORITHM, PPO)
        self._metrics  = metrics_store if metrics_store is not None else {}
        self._env: Optional[UrbanTrafficEnv] = None

        # Ensure save / log dirs exist
        Path(MODEL_SAVE_PATH).parent.mkdir(parents=True, exist_ok=True)
        Path(LOG_DIR).mkdir(parents=True, exist_ok=True)

    # ── Training ─────────────────────────────────────────────────────────────

    def train(self, n_envs: int = 1) -> None:
        """
        Blocking training loop.
        """
        logger.info(f"Starting {RL_ALGORITHM} training for {TOTAL_TIMESTEPS} timesteps …")

        def make_env():
            env = UrbanTrafficEnv()
            return Monitor(env, LOG_DIR)

        vec_env = DummyVecEnv([make_env] * n_envs)

        checkpoint_cb = CheckpointCallback(
            save_freq     = max(1, TOTAL_TIMESTEPS // 20),
            save_path     = str(Path(MODEL_SAVE_PATH).parent),
            name_prefix   = "agent_ckpt",
        )
        metrics_cb = MetricsCallback(self._metrics)

        policy_kwargs: Dict[str, Any] = {
            "net_arch": [256, 256, 128],
        }

        if RL_ALGORITHM == "PPO":
            self._model = PPO(
                "MlpPolicy",
                vec_env,
                learning_rate    = 3e-4,
                n_steps          = 512,
                batch_size       = 64,
                n_epochs         = 10,
                gamma            = 0.99,
                gae_lambda       = 0.95,
                clip_range       = 0.2,
                ent_coef         = 0.01,
                verbose          = 1,
                tensorboard_log  = LOG_DIR,
                policy_kwargs    = policy_kwargs,
            )
        else:  # DQN – action must be Discrete; wrap continuous to discrete
            self._model = DQN(
                "MlpPolicy",
                vec_env,
                learning_rate         = 1e-4,
                buffer_size           = 50_000,
                learning_starts       = 1000,
                batch_size            = 64,
                gamma                 = 0.99,
                target_update_interval= 1000,
                exploration_fraction  = 0.3,
                verbose               = 1,
                tensorboard_log       = LOG_DIR,
            )

        self._model.learn(
            total_timesteps = TOTAL_TIMESTEPS,
            callback        = [checkpoint_cb, metrics_cb],
        )
        self._model.save(MODEL_SAVE_PATH)
        logger.info(f"Model saved → {MODEL_SAVE_PATH}")

    # ── Inference ────────────────────────────────────────────────────────────

    def load(self, path: Optional[str] = None) -> bool:
        p = path or MODEL_SAVE_PATH
        try:
            if RL_ALGORITHM == "PPO":
                self._model = PPO.load(p)
            else:
                self._model = DQN.load(p)
            logger.info(f"Model loaded from {p}")
            return True
        except Exception as exc:
            logger.warning(f"Model load failed ({exc}). Agent will use random policy.")
            return False

    def predict(self, obs: np.ndarray) -> np.ndarray:
        """Return action for a single observation (inference mode)."""
        if self._model is None:
            # Untrained: return zero actions (keep default timings)
            return np.zeros(_ACTION_DIM, dtype=np.float32)
        action, _ = self._model.predict(obs, deterministic=True)
        return action

    # ── Episode runner (used by live API) ────────────────────────────────────

    def run_live_episode(self) -> Generator[dict, None, None]:
        """
        Runs a full episode step-by-step, yielding metric dicts.
        Intended to be consumed by an async API background task.
        """
        env = UrbanTrafficEnv()
        obs, _ = env.reset()
        done = False
        ep_reward = 0.0
        step = 0

        while not done:
            action = self.predict(obs)
            obs, reward, terminated, truncated, info = env.step(action)
            done      = terminated or truncated
            ep_reward += reward
            step      += 1

            snap = env.current_snapshot
            if snap:
                self._metrics.update({
                    "timestep":       step,
                    "avg_wait_s":     snap.avg_wait,
                    "congestion_pct": info.get("congestion_pct", 0),
                    "delta_emissions_g": info.get("delta_emissions_g", 0),
                    "throughput":     snap.throughput,
                    "transit_delay_s": info.get("transit_delay_s", 0),
                    "sim_step":       snap.step,
                    "ep_reward":      round(ep_reward, 2),
                })
                yield {
                    "metrics": dict(self._metrics),
                    "snapshot": snap,
                }

        env.close()
