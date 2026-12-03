"""Discretize the observation into states for tabular Q-learning (design doc section 4).

  base   : nearest enemy direction 8  x  distance 3  x  wall 9  x  hp 3        =   648
  orb    : base  x  nearest XP orb direction 5 (4 directions + none)            = 3,240
  enemy2 : base  x  second-nearest enemy direction 4                            = 2,592
           (no second enemy: reuse the nearest enemy's direction, so it adds no information)

The two larger variants test the stage-2 hypothesis that the state representation, not the
amount of training, is the bottleneck (and how much a bigger table costs in experience).
"""
import numpy as np

from . import features as F

NEAR_DISTANCE = 3.0     # closer than this: near
MID_DISTANCE = 7.0      # closer than this: mid, else far (also when no enemy)
WALL_MARGIN = 6.0       # within this distance of a wall counts as near that wall
HP_LOW, HP_MID = 1 / 3, 2 / 3
NUM_STATES = 8 * 3 * 9 * 3


def _direction(vec, bins):
    """Index of the closest of `bins` evenly spaced directions (0 = +x, counter-clockwise)."""
    angle = np.arctan2(vec[:, 1], vec[:, 0])
    return np.round(angle / (2 * np.pi / bins)).astype(np.int64) % bins


def state(obs):
    rel, present = F.enemies(obs)
    nearest = rel[:, 0]
    has = present[:, 0]
    direction = np.where(has, _direction(nearest, 8), 0)
    dist = np.linalg.norm(nearest, axis=1)
    dist_bin = np.where(~has, 2, np.where(dist < NEAR_DISTANCE, 0, np.where(dist < MID_DISTANCE, 1, 2)))

    p = F.player(obs)
    edge = F.ARENA - WALL_MARGIN
    wx = np.where(p[:, 0] < -edge, 0, np.where(p[:, 0] > edge, 2, 1))
    wy = np.where(p[:, 1] < -edge, 0, np.where(p[:, 1] > edge, 2, 1))
    wall = wx * 3 + wy

    h = F.hp(obs)
    hp_bin = np.where(h < HP_LOW, 0, np.where(h < HP_MID, 1, 2))
    return ((direction * 3 + dist_bin) * 9 + wall) * 3 + hp_bin


def state_orb(obs):
    rel, has = F.orb(obs)
    return state(obs) * 5 + np.where(has, _direction(rel, 4), 4)


def state_enemy2(obs):
    rel, present = F.enemies(obs)
    second = np.where(present[:, 1:2], rel[:, 1], rel[:, 0])
    return state(obs) * 4 + _direction(second, 4)


STATES = {"base": (state, NUM_STATES), "orb": (state_orb, NUM_STATES * 5), "enemy2": (state_enemy2, NUM_STATES * 4)}


def for_size(num_states):
    """State function matching a saved Q table's row count."""
    return next(fn for fn, n in STATES.values() if n == num_states)
