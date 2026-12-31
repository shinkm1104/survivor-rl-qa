"""Run the 10M movement experiment and evaluate both algorithms on identical games."""
import csv
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import mean, stdev

from survivor_rl.env import CLASS_NAMES


HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "compare-dqn-10m"
TABLES = OUT.parent / "q-learning-steps-10m"
SEEDS = range(3)
CLASSES = range(len(CLASS_NAMES))


def run(name, *args):
    # A successful child process is the completion marker, not an intermediate weight file.
    done = OUT / f"{name}.done"
    if done.exists():
        return
    print("start", name, flush=True)
    with (OUT / f"{name}.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, "-u", *map(str, args)], cwd=HERE, check=True,
                       stdout=log, stderr=subprocess.STDOUT,
                       env=dict(os.environ, PYTHONUTF8="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1"))
    done.touch()
    print("done", name, flush=True)


def train(c, seed):
    run(f"train-class{c}-seed{seed}", "train_dqn.py", "--class", c, "--seed", seed,
        "--steps", 10_000_000, "--eps-steps", 2_000_000, "--eval-every", 500_000,
        "--chooser", "random", "--max-time", 300, "--envs", 16, "--out", OUT / "models")


def evaluate(agent, seed):
    name = f"{agent}-seed{seed}"
    run(name, "eval.py", "--agents", agent, "--chooser", "random", "--max-time", 300,
        "--q-dir", TABLES, "--q-tag", f"base_seed{seed}", "--dqn-dir", OUT / "models",
        "--dqn-seed", seed, "--out", OUT / name)


def read_games(agent, seed, c):
    with (OUT / f"{agent}-seed{seed}" / "games.csv").open(encoding="utf-8") as file:
        games = [r for r in csv.DictReader(file) if int(r["class"]) == c and r["agent"] == agent]
    if sorted(int(r["seed"]) for r in games) != list(range(900000, 900100)):
        raise ValueError(f"Unexpected evaluation seeds for {agent} {seed} {c}")
    times = [float(r["time"]) for r in games]
    return mean(times), mean(t >= 299.999 for t in times), mean(float(r["kills"]) for r in games)


def report():
    lines = ["# 이동 정책 비교 · 1,000만 스텝", "",
             "각 마법사를 시드 0·1·2로 학습하고, 각 모델을 동일한 100판에서 평가했다. "
             "생존 시간은 학습 시드별 평균의 평균 ± 표본 표준편차다. 차이는 DQN에서 기본형 Q표를 뺀 값이다.", "",
             "| 마법사 | Q표(초) | DQN(초) | 차이(초) | Q표 완주율 | DQN 완주율 | Q표 처치 | DQN 처치 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    with (OUT / "by-seed.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["class", "train_seed", "agent", "mean_time", "clear_rate", "kills"])
        for c in CLASSES:
            stats = []
            for agent in ("q", "dqn"):
                rows = [read_games(agent, s, c) for s in SEEDS]
                for s, row in enumerate(rows):
                    writer.writerow([c, s, agent, *row])
                times, clears, kills = zip(*rows)
                stats.append((mean(times), stdev(times), mean(clears), mean(kills)))
            q, d = stats
            lines.append(f"| {CLASS_NAMES[c]} | {q[0]:.1f} ± {q[1]:.1f} | {d[0]:.1f} ± {d[1]:.1f} "
                         f"| {d[0]-q[0]:+.1f} | {q[2]:.1%} | {d[2]:.1%} | {q[3]:.1f} | {d[3]:.1f} |")
    lines.extend(["", "기존 1,000만 스텝 Q표를 현재 Unity 빌드에서 재평가했다. "
                  "두 방식은 입력 특징과 학습 방법이 모두 달라 결과 차이를 신경망만의 효과로 해석할 수 없다."])
    (OUT / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for seed in SEEDS:
        for c in CLASSES:
            if not (TABLES / f"q_class{c}_base_seed{seed}.npy").is_file():
                raise FileNotFoundError(f"Missing Q table for class {c}, seed {seed}")
    with ThreadPoolExecutor(4) as trainers, ThreadPoolExecutor(1) as evaluator:
        tasks = {trainers.submit(train, c, s): s for s in SEEDS for c in CLASSES}
        evaluations = [evaluator.submit(evaluate, "q", s) for s in SEEDS]
        completed = [0] * len(SEEDS)
        for task in as_completed(tasks):
            task.result()
            s = tasks[task]
            completed[s] += 1
            if completed[s] == len(CLASSES):
                evaluations.append(evaluator.submit(evaluate, "dqn", s))
        for task in evaluations:
            task.result()
    report()
    print("finished", OUT / "comparison.md", flush=True)


if __name__ == "__main__":
    main()
