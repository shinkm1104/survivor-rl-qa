"""Vanilla DQN for batched SurvivorEnv movement decisions."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .env import NUM_ACTIONS, OBS_SIZE
from . import tabular

CAPACITY = 100_000
BATCH_SIZE = 64
WARMUP = 1_000
TRAIN_EVERY = 4
SYNC_EVERY = 1_000

# Use the exact base Q-table row, then one-hot its four components separately.
_BINS = (8, 3, 9, 3)
_INDICES = np.unravel_index(np.arange(tabular.NUM_STATES), _BINS)
_BASE_FEATURES = np.concatenate([np.eye(n, dtype=np.float32)[idx]
                                 for n, idx in zip(_BINS, _INDICES)], axis=1)
INPUT_DIMS = {"full": OBS_SIZE, "base": sum(_BINS), "minimal": 5}


def encode(obs, features):
    if features == "base":
        return _BASE_FEATURES[tabular.state(obs)]
    if features == "minimal":
        # Nearest enemy dx/dy, player x/y and HP, normalized by Unity.
        return obs[:, [0, 1, 24, 25, 26]]
    if features == "full":
        return obs
    raise ValueError(features)


class DQN:
    def __init__(self, seed=0, gamma=0.99, lr=1e-4, features="full"):
        self.features = features
        width = INPUT_DIMS[features]
        self.rng = np.random.default_rng(seed)
        self.gamma = gamma
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(seed)
            self.online = nn.Sequential(
                nn.Linear(width, 128), nn.ReLU(),
                nn.Linear(128, 128), nn.ReLU(),
                nn.Linear(128, NUM_ACTIONS),
            )
        self.target = deepcopy(self.online).requires_grad_(False)
        self.optimizer = torch.optim.Adam(self.online.parameters(), lr=lr)
        self.steps = 0
        self.updates = 0
        self.states = np.empty((CAPACITY, width), np.float32)
        self.actions = np.empty(CAPACITY, np.int64)
        self.rewards = np.empty(CAPACITY, np.float32)
        self.next_states = np.empty_like(self.states)
        self.terminated = np.empty(CAPACITY, bool)

    @torch.no_grad()
    def act(self, obs, epsilon=0.0):
        obs = encode(obs, self.features)
        actions = self.online(torch.as_tensor(obs, dtype=torch.float32)).argmax(1).numpy()
        if epsilon > 0:
            explore = self.rng.random(len(obs)) < epsilon
            actions[explore] = self.rng.integers(NUM_ACTIONS, size=explore.sum())
        return actions

    def update(self, obs, actions, reward, next_obs, term, active):
        """Count only live slots, retaining the schedule across uneven batches."""
        obs = encode(obs, self.features)
        next_obs = encode(next_obs, self.features)
        losses = []
        for i in np.flatnonzero(active):
            j = self.steps % CAPACITY
            self.states[j] = obs[i]
            self.actions[j] = actions[i]
            self.rewards[j] = reward[i]
            self.next_states[j] = next_obs[i]
            self.terminated[j] = term[i]
            self.steps += 1
            if self.steps >= WARMUP and self.steps % TRAIN_EVERY == 0:
                losses.append(self._learn())
                self.updates += 1
            if self.steps % SYNC_EVERY == 0:
                self.target.load_state_dict(self.online.state_dict())
        return sum(losses) / len(losses) if losses else None

    @torch.no_grad()
    def _targets(self, rewards, next_states, terminated):
        # Only death ends the return. Time limits keep the pre-reset next state.
        future = self.target(next_states).amax(dim=1)
        return rewards + self.gamma * future.masked_fill(terminated, 0.)

    def _learn(self):
        indices = self.rng.integers(min(self.steps, CAPACITY), size=BATCH_SIZE)
        fields = self.states, self.actions, self.rewards, self.next_states, self.terminated
        states, actions, rewards, next_states, term = (torch.from_numpy(x[indices]) for x in fields)
        predicted = self.online(states).gather(1, actions[:, None]).squeeze(1)
        loss = nn.functional.huber_loss(predicted, self._targets(rewards, next_states, term))
        self.optimizer.zero_grad(set_to_none=True)
        loss.backward()
        self.optimizer.step()
        return loss.item()

    def save(self, path):
        """Store inference weights only, without replay or optimizer state."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save(self.online.state_dict(), path)

    @classmethod
    def load(cls, path):
        weights = torch.load(path, map_location="cpu", weights_only=True)
        # Existing checkpoints are bare state dicts. Each feature set has a unique width.
        width = weights["0.weight"].shape[1]
        modes = [name for name, size in INPUT_DIMS.items() if size == width]
        if len(modes) != 1:
            raise ValueError(f"Unknown or ambiguous input width: {width}")
        agent = cls(features=modes[0])
        agent.online.load_state_dict(weights)
        agent.target.load_state_dict(weights)
        agent.online.eval()
        return agent
