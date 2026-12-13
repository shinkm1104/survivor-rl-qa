"""2단계 학습: 마법사 한 명의 Q 표를 스텝 기준으로 학습한다.

uv run python train_q.py --class 0 --steps 10000000 --seed 0 --states base

- 학습량은 에피소드가 아니라 스텝으로 센다(마법사마다 판 길이가 달라서). 상한에 닿으면 새 판은 시작하지 않고
  진행 중인 판만 끝낸다.
- 탐험률(ε)은 처음 --eps-steps 스텝 동안 매 스텝 선형으로 줄고, 그 뒤로는 --eps-end를 유지한다.
- --eval-every 스텝마다 학습을 멈추고, 그때의 Q 표로 검증 시드 100판을 탐험률 0으로 플레이해 학습 곡선을 남긴다.
  검증 시드(800000~)는 최종 평가 시드(900000~)와 분리한다. 검증 판의 스텝은 학습량에 넣지 않는다.
"""
import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np

from survivor_rl.env import CLASS_NAMES, SurvivorEnv, run_episodes
from survivor_rl.qlearning import QLearner

TRAIN_SEED_MAX = 800000  # 검증 시드(800000~)·평가 시드(900000~)와 겹치지 않게
VALIDATION_SEEDS = range(800000, 800100)


def validate(env, learner, cls, max_time):
    rows = run_episodes(env, lambda o, c: learner.greedy(learner.state(o)), [(cls, s) for s in VALIDATION_SEEDS])
    t = np.array([r["time"] for r in rows])
    return float(t.mean()), float(np.mean(t >= max_time - 1e-3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", type=int, required=True)
    ap.add_argument("--steps", type=int, default=10_000_000, help="학습 스텝 상한 (마법사당)")
    ap.add_argument("--envs", type=int, default=16)
    ap.add_argument("--alpha", type=float, default=0.1)
    ap.add_argument("--gamma", type=float, default=0.99)
    ap.add_argument("--eps-start", type=float, default=1.0)
    ap.add_argument("--eps-end", type=float, default=0.05)
    ap.add_argument("--eps-steps", type=int, default=2_000_000, help="탐험률이 줄어드는 스텝 수")
    ap.add_argument("--eval-every", type=int, default=500_000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--states", choices=["base", "orb", "enemy2"], default="base",
                    help="base 648, orb +구슬 방향 3,240, enemy2 +두 번째 적 방향 2,592")
    ap.add_argument("--chooser", choices=["rule", "random"], default="random", help="level-up card choice inside Unity")
    ap.add_argument("--max-time", type=float, default=300)
    ap.add_argument("--out", default="../results/q-learning")
    ap.add_argument("--resume", action="store_true", help="같은 이름의 결과가 있으면 그 Q 표에서 --steps까지 이어서 학습")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"class{args.cls}_{args.states}_seed{args.seed}"

    rng = np.random.default_rng(args.seed * 1000 + args.cls)
    learner = QLearner(args.alpha, args.gamma, seed=args.seed * 1000 + args.cls, states=args.states)
    n = args.envs
    steps = episodes = 0
    next_eval = args.eval_every
    train_seconds = 0.0
    recent = []
    curve = []
    if args.resume and (out / f"curve_{tag}.csv").exists():
        # Continue a finished run up to a larger --steps: same table, same curve, fresh training seeds.
        with open(out / f"curve_{tag}.csv", encoding="utf-8") as f:
            ints = {"steps", "episodes", "visited_states", "num_states"}
            curve = [{k: (None if v in ("", "None") else int(float(v)) if k in ints else float(v)) for k, v in r.items()}
                     for r in csv.DictReader(f)]
        learner.q = np.load(out / f"q_{tag}.npy")
        learner.visits = np.load(out / f"visits_{tag}.npy")
        last = curve[-1]
        steps, episodes, train_seconds = int(last["steps"]), int(last["episodes"]), float(last["train_seconds"])
        next_eval = (steps // args.eval_every + 1) * args.eval_every
        rng = np.random.default_rng([args.seed * 1000 + args.cls, steps])
        print(f"이어서 학습: {steps:,}스텝 → {args.steps:,}스텝", flush=True)

    def log_point(val_env):
        nonlocal train_seconds
        mean_time, clear = validate(val_env, learner, args.cls, args.max_time)
        visits = learner.visits.sum(axis=1)
        curve.append({"steps": steps, "episodes": episodes, "epsilon": round(eps, 4),
                      "val_mean_time": round(mean_time, 2), "val_clear_rate": clear,
                      "train_mean_time": round(float(np.mean(recent)), 2) if recent else None,
                      "visited_states": int((visits > 0).sum()), "num_states": len(visits),
                      "mean_visits_per_cell": round(float(learner.visits.mean()), 1),
                      "train_seconds": round(train_seconds, 1)})
        recent.clear()
        c = curve[-1]
        print(f"[{CLASS_NAMES[args.cls]} {args.states} s{args.seed}] {steps:>10,}스텝 {episodes:6d}판 ε={eps:.3f} "
              f"검증 {mean_time:6.1f}s/{clear*100:4.1f}% 방문 {c['visited_states']}/{c['num_states']} "
              f"학습 {train_seconds:.0f}s", flush=True)

    with SurvivorEnv(num_envs=n, chooser=args.chooser, max_time=args.max_time) as env, \
            SurvivorEnv(num_envs=len(VALIDATION_SEEDS), chooser=args.chooser, max_time=args.max_time) as val_env:
        classes = np.full(n, args.cls, np.int32)
        obs, _ = env.reset(classes, rng.integers(0, TRAIN_SEED_MAX, n))
        active = np.ones(n, bool)
        eps = args.eps_start
        tick = time.perf_counter()
        while active.any():
            eps = max(args.eps_end, args.eps_start + (args.eps_end - args.eps_start) * steps / args.eps_steps)
            actions = np.where(active, learner.act(obs, eps), 0)
            next_obs, reward, term, trunc, info = env.step(actions)
            learner.update(obs, actions, reward, next_obs, term, active)
            steps += int(active.sum())
            finished = active & (term | trunc)
            restart = finished & (steps < args.steps)
            active &= ~(finished & ~restart)
            if finished.any():
                episodes += int(finished.sum())
                recent.extend(info["time"][finished].tolist())
            obs = env.reset(classes, np.where(restart, rng.integers(0, TRAIN_SEED_MAX, n), -1), restart)[0] \
                if restart.any() else next_obs
            if steps >= next_eval or not active.any():
                train_seconds += time.perf_counter() - tick
                log_point(val_env)
                next_eval += args.eval_every
                tick = time.perf_counter()

    np.save(out / f"q_{tag}.npy", learner.q)
    np.save(out / f"visits_{tag}.npy", learner.visits)
    with open(out / f"curve_{tag}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(curve[0]))
        w.writeheader()
        w.writerows(curve)
    (out / f"config_{tag}.json").write_text(json.dumps(vars(args), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
