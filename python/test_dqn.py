"""Fast CPU checks without a Unity process."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

from survivor_rl.dqn import DQN, encode
from survivor_rl import tabular
from survivor_rl.env import NUM_ACTIONS, OBS_SIZE
from train_dqn import training_reward


class TestTrainingReward(unittest.TestCase):
    def test_progress_only_and_death(self):
        before = {"level": np.array([1, 3, 5, 2]), "kills": np.array([0, 4, 8, 6])}
        after = {"level": np.array([3, 3, 1, 3]), "kills": np.array([3, 4, 0, 7])}
        dead = np.array([False, False, False, True])
        base = np.array([.01, .01, .01, -1.], dtype=np.float32)
        for level, kill, first in [(0, 0, .01), (.1, 0, .21), (0, .01, .04), (.1, .01, .24)]:
            actual = training_reward(base, before, after, dead, level, kill)
            np.testing.assert_allclose(actual, [first, .01, .01, -1.])
        np.testing.assert_allclose(base, [.01, .01, .01, -1.])


def batch(n):
    obs = np.ones((n, OBS_SIZE), np.float32)
    return obs, np.zeros(n, int), np.full(n, .01), obs * 2, np.zeros(n, bool), np.ones(n, bool)


class TestDQN(unittest.TestCase):
    def test_all_table_rows(self):
        obs = np.zeros((648, OBS_SIZE), np.float32)
        for i, (direction, distance, wall, hp) in enumerate(np.ndindex(8, 3, 9, 3)):
            angle = direction * np.pi / 4
            obs[i, :2] = np.array([np.cos(angle), np.sin(angle)]) * (1, 5, 9)[distance] / 32
            obs[i, 24:26] = (np.array(divmod(wall, 3)) - 1) * .95
            obs[i, 26] = (.1, .5, .9)[hp]
        np.testing.assert_array_equal(tabular.state(obs), np.arange(648))
        encoded = encode(obs, "base")
        self.assertEqual(encoded.shape, (648, 23))
        parts = np.split(encoded, [8, 11, 20], axis=1)
        for part in parts:
            np.testing.assert_array_equal(part.sum(1), np.ones(648))
        recovered = np.ravel_multi_index([part.argmax(1) for part in parts], (8, 3, 9, 3))
        np.testing.assert_array_equal(recovered, np.arange(648))

    def test_feature_inputs_and_reload(self):
        obs = np.random.default_rng(5).random((16, OBS_SIZE), dtype=np.float32)
        expected = obs[:, [0, 1, 24, 25, 26]].copy()
        np.testing.assert_array_equal(encode(obs, "minimal"), expected)
        other = obs.copy()
        other[:, 2:24] = 0
        other[:, 27:] = 0
        for mode in ("base", "minimal"):
            np.testing.assert_array_equal(encode(obs, mode), encode(other, mode))
            agent = DQN(features=mode)
            agent.update(obs, agent.act(obs), np.ones(16), obs / 2,
                         np.zeros(16, bool), np.ones(16, bool))
            np.testing.assert_array_equal(agent.states[:16], encode(obs, mode))
            np.testing.assert_array_equal(agent.next_states[:16], encode(obs / 2, mode))
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "model.pt"
                agent.save(path)
                loaded = DQN.load(path)
                self.assertEqual(loaded.features, mode)
                np.testing.assert_array_equal(loaded.act(obs), agent.act(obs))

    def test_schedule_and_inactive_slots(self):
        agent = DQN()
        data = batch(1000)
        data[-1][0] = False
        data[0][0] = np.nan
        self.assertIsNone(agent.update(*data))
        self.assertEqual((agent.steps, agent.updates), (999, 0))
        self.assertTrue(np.isfinite(agent.states[:999]).all())
        before = agent.online[-1].bias.detach().clone()
        self.assertTrue(np.isfinite(agent.update(*batch(4))))
        self.assertEqual((agent.steps, agent.updates), (1003, 1))
        self.assertFalse(torch.equal(before, agent.online[-1].bias))
        torch.testing.assert_close(agent.target.state_dict(), agent.online.state_dict())
        agent.update(*batch(1))
        self.assertEqual(agent.updates, 2)
        self.assertFalse(torch.equal(agent.online[-1].bias, agent.target[-1].bias))

    def test_bootstrap_on_time_limit_but_not_death(self):
        agent = DQN(gamma=.5)
        agent.target[-1].weight.zero_()
        agent.target[-1].bias.zero_()
        agent.target[-1].bias[4] = 3
        values = agent._targets(torch.tensor([-1., .01]), torch.zeros(2, OBS_SIZE),
                                torch.tensor([True, False]))
        torch.testing.assert_close(values, torch.tensor([-1., 1.51]))
        self.assertFalse(values.requires_grad)

    @patch("survivor_rl.dqn.CAPACITY", 3)
    def test_replay_wraps(self):
        data = batch(5)
        data[2][:] = np.arange(5)
        agent = DQN()
        agent.update(*data)
        np.testing.assert_array_equal(agent.rewards, [3, 4, 2])

    def test_seed_exploration_and_checkpoint(self):
        obs = batch(128)[0]
        agent = DQN(seed=7)
        random_actions = agent.act(obs, 1.)
        self.assertEqual(random_actions.shape, (128,))
        np.testing.assert_array_equal(random_actions, DQN(seed=7).act(obs, 1.))
        np.testing.assert_array_equal(np.unique(random_actions), np.arange(NUM_ACTIONS))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.pt"
            agent.save(path)
            loaded = DQN.load(path)
            torch.testing.assert_close(agent.online.state_dict(), loaded.online.state_dict())
            np.testing.assert_array_equal(loaded.act(obs), agent.act(obs))


if __name__ == "__main__":
    unittest.main()
