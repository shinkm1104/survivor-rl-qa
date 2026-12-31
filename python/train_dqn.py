"""3단계 이동 학습. uv run --extra dqn python train_dqn.py --class 0"""
import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np
import torch

from survivor_rl.dqn import DQN, INPUT_DIMS
from survivor_rl.env import CLASS_NAMES, SurvivorEnv, run_episodes
from train_q import TRAIN_SEED_MAX, VALIDATION_SEEDS


def training_reward(base, previous, current, dead, level_bonus, kill_bonus):
    """Reward new progress once per decision. Death keeps its original penalty."""
    if not (level_bonus or kill_bonus):
        return base
    levels = np.maximum(current["level"] - previous["level"], 0)
    kills = np.maximum(current["kills"] - previous["kills"], 0)
    return np.where(dead, base, base + levels * level_bonus + kills * kill_bonus)


def train(args, env, val_env, out, tag):
    seed = args.seed * 1000 + args.cls
    rng = np.random.default_rng(seed)
    agent = DQN(seed=seed, lr=args.lr, gamma=args.gamma, features=args.features)
    classes = np.full(args.envs, args.cls, np.int32)
    active = np.ones(args.envs, bool)
    jobs = [(args.cls, s) for s in VALIDATION_SEEDS]
    next_eval = args.eval_every
    episodes = 0
    train_seconds = 0.
    recent, losses = [], []
    obs, previous = env.reset(classes, rng.integers(TRAIN_SEED_MAX, size=args.envs))
    with (out / f"curve_{tag}.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["steps", "episodes", "epsilon", "val_mean_time", "val_clear_rate",
                         "train_mean_time", "train_seconds", "updates", "mean_loss",
                         "val_mean_kills", "val_mean_level"])
        start = time.perf_counter()
        while active.any():
            eps = max(0.05, 1.0 - 0.95 * agent.steps / args.eps_steps)
            actions = np.where(active, agent.act(obs, eps), 0)
            following, reward, term, trunc, info = env.step(actions)
            reward = training_reward(reward, previous, info, term, args.level_bonus, args.kill_bonus)
            loss = agent.update(obs, actions, reward, following, term, active)
            if loss is not None:
                losses.append(loss)
            finished = active & (term | trunc)
            episodes += int(finished.sum())
            recent.extend(info["time"][finished].tolist())
            obs, previous = following, info
            # 2단계와 같이 상한 이후에는 진행 중인 판만 마친다.
            if agent.steps >= args.steps:
                active[finished] = False
            elif finished.any():
                obs, previous = env.reset(classes, rng.integers(TRAIN_SEED_MAX, size=args.envs), finished)

            if agent.steps < next_eval and active.any():
                continue
            train_seconds += time.perf_counter() - start
            rows = run_episodes(val_env, lambda o, c: agent.act(o), jobs)
            times = np.array([r["time"] for r in rows])
            clear = np.mean(times >= args.max_time - 1e-3)
            # Preserve each evaluated policy, including the last partial interval.
            # Each step directory can be passed directly to eval.py --dqn-dir.
            filename = f"dqn_{tag}.pt"
            agent.save(out / "checkpoints" / f"step_{agent.steps:08d}" / filename)
            agent.save(out / filename)
            writer.writerow([agent.steps, episodes, eps, times.mean(), clear,
                             np.mean(recent) if recent else None, train_seconds,
                             agent.updates, np.mean(losses) if losses else None,
                             np.mean([r["kills"] for r in rows]), np.mean([r["level"] for r in rows])])
            file.flush()
            print(f"{CLASS_NAMES[args.cls]} {agent.steps:,} steps, {agent.updates:,} updates, "
                  f"validation {times.mean():.2f}s ({clear:.1%}), training {train_seconds:.1f}s", flush=True)
            recent.clear()
            losses.clear()
            next_eval = (agent.steps // args.eval_every + 1) * args.eval_every
            start = time.perf_counter()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", type=int, choices=range(len(CLASS_NAMES)), required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--features", choices=INPUT_DIMS, default="full",
                    help="base: Q표와 같은 23개 원핫 값, minimal: 연속 5개, full: 원본 30개")
    ap.add_argument("--steps", type=int, default=1_000_000)
    ap.add_argument("--envs", type=int, default=16)
    ap.add_argument("--eps-steps", type=int, default=100_000)
    ap.add_argument("--eval-every", type=int, default=100_000)
    ap.add_argument("--max-time", type=float, default=300.)
    ap.add_argument("--chooser", choices=["random", "rule"], default="random")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--gamma", type=float, default=0.99)
    ap.add_argument("--level-bonus", type=float, default=0., help="레벨이 1 오를 때마다 받는 추가 보상")
    ap.add_argument("--kill-bonus", type=float, default=0., help="적 1명 처치당 추가 보상")
    ap.add_argument("--out")
    args = ap.parse_args()
    if min(args.steps, args.envs, args.eps_steps, args.eval_every, args.max_time, args.lr) <= 0:
        ap.error("step counts, envs, max-time and lr must be positive")
    if args.seed < 0 or not 0 <= args.gamma <= 1:
        ap.error("expected seed >= 0 and gamma in [0, 1]")
    if not all(np.isfinite(x) and x >= 0 for x in (args.level_bonus, args.kill_bonus)):
        ap.error("bonuses must be finite and nonnegative")
    if args.out is None:
        args.out = "../results/dqn"
        if args.features != "full":
            args.out += f"-{args.features}"
        if args.level_bonus or args.kill_bonus:
            args.out += f"-level{args.level_bonus}-kill{args.kill_bonus}"
    torch.set_num_threads(1)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"class{args.cls}_seed{args.seed}"
    (out / f"config_{tag}.json").write_text(json.dumps(vars(args), indent=2), encoding="utf-8")
    options = dict(chooser=args.chooser, max_time=args.max_time)
    with SurvivorEnv(args.envs, **options) as env, SurvivorEnv(len(VALIDATION_SEEDS), **options) as val_env:
        train(args, env, val_env, out, tag)


if __name__ == "__main__":
    main()
