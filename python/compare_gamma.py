"""파동술사 할인율 실험. 기존 0.99 최종 평가와 동일한 평가 시드 100개를 쓴다."""
import csv
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import mean, stdev

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "results" / "compare-dqn-10m"
OUT = BASE.parent / "pulse-gamma-10m"
GAMMAS = ("0.99", "0.995", "0.999")
SEEDS = range(3)
SETTINGS = dict(cls=0, steps=10_000_000, eps_steps=2_000_000, eval_every=500_000,
                envs=16, lr=0.0001, chooser="random", max_time=300)


def model_dir(gamma):
    return (BASE if gamma == "0.99" else OUT / gamma) / "models"


def check_config(gamma, seed):
    path = model_dir(gamma) / f"config_class0_seed{seed}.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for key, expected in dict(SETTINGS, seed=seed, gamma=float(gamma)).items():
        if cfg[key] != expected:
            raise ValueError(f"{path}: {key} differs from {expected}")


def read(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def measure(gamma, seed):
    check_config(gamma, seed)
    directory = BASE if gamma == "0.99" else OUT / gamma
    games = [r for r in read(directory / f"dqn-seed{seed}/games.csv")
             if r["agent"] == "dqn" and int(r["class"]) == 0]
    if sorted(int(r["seed"]) for r in games) != list(range(900000, 900100)):
        raise ValueError(f"Evaluation seeds mismatched: {gamma}, {seed}")
    times = [float(r["time"]) for r in games]
    return dict(gamma=gamma, seed=seed, seconds=mean(times),
                clears=sum(t >= 299.999 for t in times),
                kills=mean(float(r["kills"]) for r in games),
                level=mean(float(r["level"]) for r in games))


def run(folder, name, *args):
    with (folder / f"{name}.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, "-u", *map(str, args)], cwd=HERE,
                       env=dict(os.environ, PYTHONUTF8="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1"),
                       stdout=log, stderr=subprocess.STDOUT, check=True)


def experiment(gamma, seed):
    folder = OUT / gamma
    model = model_dir(gamma)
    options = []
    for key, value in SETTINGS.items():
        options.extend(["--class" if key == "cls" else "--" + key.replace("_", "-"), value])
    run(folder, f"train-seed{seed}", "train_dqn.py", *options, "--seed", seed,
        "--gamma", gamma, "--out", model)
    check_config(gamma, seed)
    rows = read(model / f"curve_class0_seed{seed}.csv")
    steps = [int(row["steps"]) for row in rows]
    expected = range(SETTINGS["eval_every"], SETTINGS["steps"] + 1, SETTINGS["eval_every"])
    if not set(expected).issubset(steps):
        raise ValueError(f"Missing validation steps: {steps}")
    for step in steps:
        path = model / "checkpoints" / f"step_{step:08d}" / f"dqn_class0_seed{seed}.pt"
        if not path.stat().st_size:
            raise ValueError(f"Empty checkpoint: {path}")
    run(folder, f"eval-seed{seed}", "eval.py", "--agents", "dqn", "--classes", 0,
        "--dqn-dir", model, "--dqn-seed", seed, "--max-time", 300, "--chooser", "random",
        "--out", folder / f"dqn-seed{seed}")
    return measure(gamma, seed)


def report(rows):
    rows = sorted(rows, key=lambda r: (r["gamma"], r["seed"]))
    with (OUT / "by-seed.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# 파동술사 DQN 할인율 비교", "", f"신규 모델 평가 {len(rows)-3}/6개 완료", "",
             "학습 시드 0·1·2의 최종 모델을 같은 100판씩 평가했다. "
             "생존 시간은 학습 시드별 평균의 평균 ± 표본 표준편차다. 0.99는 기존 평가다.", "",
             "| 할인율 | 평균 생존(초) | 0.99 대비(초) | 5분 완주 | 평균 처치 | 평균 레벨 |",
             "|---|---:|---:|---:|---:|---:|"]
    baseline = mean(r["seconds"] for r in rows if r["gamma"] == "0.99")
    for gamma in GAMMAS:
        group = [r for r in rows if r["gamma"] == gamma]
        if len(group) != 3:
            lines.append(f"| {gamma} | 평가 {len(group)}/3 | — | — | — | — |")
            continue
        times = [r["seconds"] for r in group]
        clears = sum(r["clears"] for r in group)
        lines.append(f"| {gamma} | {mean(times):.2f} ± {stdev(times):.2f} | {mean(times)-baseline:+.2f} "
                     f"| {clears}/300 ({clears/300:.2%}) | {mean(r['kills'] for r in group):.1f} "
                     f"| {mean(r['level'] for r in group):.2f} |")
    lines.extend(["", "각 실행은 1,000만 스텝 도달 후 진행 중인 판을 마쳤다. "
                  "중간 모델은 검증용으로 보존하고 최종 평가에는 마지막 가중치만 사용했다. "
                  "평균 처치와 레벨은 생존 시간의 영향도 받는다."])
    (OUT / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rows = [measure("0.99", s) for s in SEEDS]
    OUT.mkdir(exist_ok=False)
    for gamma in GAMMAS[1:]:
        (OUT / gamma).mkdir()
    report(rows)
    failures = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {pool.submit(experiment, g, s): (g, s) for g in GAMMAS[1:] for s in SEEDS}
        print("started", list(jobs.values()), flush=True)
        for job in as_completed(jobs):
            try:
                rows.append(job.result())
            except Exception as exc:
                failures.append(jobs[job])
                print("failed", jobs[job], repr(exc), file=sys.stderr, flush=True)
                continue
            report(rows)
            print("evaluated", jobs[job], flush=True)
    if failures:
        raise RuntimeError(f"Failed jobs: {failures}")
    print("finished", OUT / "comparison.md", flush=True)


if __name__ == "__main__":
    main()
