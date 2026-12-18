"""A small, action-conditioned rollout baseline. See ../docs/rl/dynamics.md."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from survivor_rl.env import SurvivorEnv, DEFAULT_EXE
from survivor_rl.features import DIRS, ARENA

STEPS = 600
HORIZONS = (1, 5, 10)


def collect(exe, seeds):
    rng = np.random.default_rng(1847)
    actions = rng.integers(0, 9, (STEPS, len(seeds)), dtype=np.uint8)
    frames = []
    with SurvivorEnv(len(seeds), exe=exe) as env:
        obs, _ = env.reset(1, seeds)  # bolt mage only
        frames.append(obs[:, [0, 1, 24, 25]].copy())
        live = [np.ones(len(seeds), dtype=bool)]
        for a in actions:
            obs, _, term, trunc, _ = env.step(a)
            frames.append(obs[:, [0, 1, 24, 25]].copy())
            live.append(live[-1] & ~(term | trunc))
    xy = np.asarray(frames, dtype=np.float64) * ARENA
    # A zero vector is also used as padding for an empty enemy slot.
    valid = np.asarray(live) & np.any(xy[:, :, :2] != 0, axis=-1)
    return xy[:, :, :2], xy[:, :, 2:], DIRS[actions].astype(np.float64), valid


def features(x, a):
    cols = [x, np.ones_like(x[..., :1])]
    if a is not None:
        cols.append(a)
    return np.concatenate(cols, axis=-1)


def fit(x, a, valid):
    mask = valid[:-1] & valid[1:]
    target = np.diff(x, axis=0)[mask]
    weights = {}
    for name, act in [('blind', None), ('action', a)]:
        inputs = features(x[:-1], act)[mask]
        weights[name] = np.linalg.lstsq(inputs, target, rcond=None)[0]
    return weights, len(target)


def evaluate(x, a, valid, weights):
    # Compare all horizons on the very same held-out windows.
    window = max(HORIZONS)
    t, i = np.where(np.lib.stride_tricks.sliding_window_view(
        valid, window + 1, axis=0).all(axis=-1))
    assert len(t) > 0
    predictions = {k: x[t, i].copy() for k in ('copy', 'blind', 'action', 'shift')}
    out = {}
    for h in range(1, window + 1):
        for name in ('blind', 'action', 'shift'):
            # One-step lag as an alignment control. The first start needs a previous action.
            u = None if name == 'blind' else a[t + h - 1 - int(name == 'shift'), i]
            w = weights['action' if name == 'shift' else name]
            predictions[name] += features(predictions[name], u) @ w
        if h in HORIZONS:
            y = x[t + h, i]
            out[str(h)] = {k: round(float(np.linalg.norm(v - y, axis=1).mean()), 6)
                           for k, v in predictions.items()}
    return out, len(t)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--exe', type=Path, default=DEFAULT_EXE)
    parser.add_argument('--out', type=Path, default=Path('dynamics_results.json'))
    args = parser.parse_args()
    seeds = list(range(610000, 610064))
    n = 48
    x, player, a, v = collect(args.exe, seeds)
    v[0] = False  # reserve one step of action history for the lagged control
    weights, pairs = fit(x[:, :n], a[:, :n], v[:, :n])
    errors, windows = evaluate(x[:, n:], a[:, n:], v[:, n:], weights)
    dll = args.exe.parent / (args.exe.stem + '_Data') / 'Managed' / 'Assembly-CSharp.dll'
    control, _ = fit(player[:, :n], a[:, :n], v[:, :n])
    player_errors, count = evaluate(player[:, n:], a[:, n:], v[:, n:], control)
    assert count == windows
    result = dict(player_errors=player_errors,
                  train_seeds=seeds[:n], test_seeds=seeds[n:], steps=STEPS,
                  assembly_sha256=hashlib.sha256(dll.read_bytes()).hexdigest(),
                  numpy=np.__version__, training_pairs=pairs, test_windows=windows,
                  metric='mean L2 in world units, nearest enemy relative position',
                  weights={k: w.tolist() for k, w in weights.items()}, errors=errors)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
