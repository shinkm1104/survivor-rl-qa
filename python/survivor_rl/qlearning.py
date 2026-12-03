"""2단계: 표 기반 Q-learning (이동 정책). 마법사마다 Q 표 하나 (648 상태 x 9 행동, 구슬 변형은 5,832 상태)."""
from pathlib import Path

import numpy as np

from .env import NUM_ACTIONS
from .tabular import STATES, for_size


class QLearner:
    def __init__(self, alpha=0.1, gamma=0.99, seed=0, states="base"):
        self.state, num_states = STATES[states]
        self.q = np.zeros((num_states, NUM_ACTIONS), dtype=np.float64)
        self.visits = np.zeros((num_states, NUM_ACTIONS), dtype=np.int64)
        self.alpha, self.gamma = alpha, gamma
        self.rng = np.random.default_rng(seed)

    def greedy(self, s):
        # Random tie-break so the untouched all-zero rows do not always pick action 0.
        noise = self.rng.random((len(s), NUM_ACTIONS)) * 1e-9
        return np.argmax(self.q[s] + noise, axis=1)

    def act(self, obs, epsilon):
        s = self.state(obs)
        a = self.greedy(s)
        explore = self.rng.random(len(s)) < epsilon
        a[explore] = self.rng.integers(0, NUM_ACTIONS, explore.sum())
        return a

    def update(self, obs, actions, reward, next_obs, terminated, active):
        """One-step Q-learning. Truncated games (time limit) still bootstrap from the next state."""
        s, s2 = self.state(obs)[active], self.state(next_obs)[active]
        a, r, term = actions[active], reward[active], terminated[active]
        target = r + self.gamma * np.where(term, 0.0, self.q[s2].max(axis=1))
        np.add.at(self.q, (s, a), self.alpha * (target - self.q[s, a]))
        np.add.at(self.visits, (s, a), 1)


class QPolicy:
    """Greedy policy that picks each game's Q table by class."""

    def __init__(self, tables):
        self.tables = tables

    @classmethod
    def load_dir(cls, directory, tag=None):
        """Load q_class{c}.npy, or q_class{c}_{tag}.npy (tag like "base_seed0") from train_q.py."""
        directory = Path(directory)
        name = (lambda c: f"q_class{c}_{tag}.npy") if tag else (lambda c: f"q_class{c}.npy")
        return cls({c: np.load(directory / name(c)) for c in range(4) if (directory / name(c)).exists()})

    def __call__(self, obs, classes):
        actions = np.zeros(len(obs), dtype=np.int64)
        for c, table in self.tables.items():
            m = classes == c
            if m.any():
                actions[m] = np.argmax(table[for_size(len(table))(obs[m])], axis=1)
        return actions
