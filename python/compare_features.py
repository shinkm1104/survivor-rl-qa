"""A–D 이동 정책 비교. uv run --extra dqn python compare_features.py"""
import csv
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from statistics import mean, stdev

from compare_gamma import BASE, SEEDS, SETTINGS, read, run
from survivor_rl.env import CLASS_NAMES, ALIVE_REWARD, DEATH_REWARD

OUT = BASE.parent / "dqn-features-10m"
MODES = {"B": "base", "C": "minimal"}
LABELS = {"A": "Q표", "B": "DQN 이산 23", "C": "DQN 연속 5", "D": "DQN 전체 30"}


def metrics(path, cls, seed, mode):
    agent = "q" if mode == "A" else "dqn"
    rows = [r for r in read(path) if int(r["class"]) == cls and r["agent"] == agent]
    if sorted(int(r["seed"]) for r in rows) != list(range(900000, 900100)):
        raise ValueError(f"Unexpected evaluation games in {path}")
    times = [float(r["time"]) for r in rows]
    return dict(mode=mode, cls=cls, seed=seed, seconds=mean(times),
                clears=sum(t >= 299.999 for t in times),
                kills=mean(float(r["kills"]) for r in rows),
                level=mean(float(r["level"]) for r in rows))


def experiment(mode, cls, seed):
    folder = OUT / mode
    models = folder / "models"
    tag = f"class{cls}_seed{seed}"
    train_done = folder / f"train_{tag}.done"
    eval_done = folder / f"eval_{tag}.done"
    dest = folder / f"eval_{tag}"
    config = dict(SETTINGS, cls=cls, seed=seed, gamma=0.99, features=MODES[mode],
                  level_bonus=0., kill_bonus=0.)
    if not train_done.exists():
        args = []
        for key, value in config.items():
            args.extend(["--class" if key == "cls" else "--" + key.replace("_", "-"), value])
        run(folder, f"train_{tag}", "train_dqn.py", *args, "--out", models)
    saved = json.loads((models / f"config_{tag}.json").read_text(encoding="utf-8"))
    if any(saved[k] != v for k, v in config.items()):
        raise ValueError(f"Config mismatch: {folder}/{tag}")
    curve = read(models / f"curve_{tag}.csv")
    steps = [int(r["steps"]) for r in curve]
    if not set(range(config["eval_every"], config["steps"] + 1, config["eval_every"])) <= set(steps):
        raise ValueError(f"Missing validation steps: {mode} {tag}")
    for step in steps:
        path = models / "checkpoints" / f"step_{step:08d}" / f"dqn_{tag}.pt"
        if not path.stat().st_size:
            raise ValueError(f"Empty weights: {path}")
    if not train_done.exists():
        train_done.touch()
    if not eval_done.exists():
        run(folder, f"eval_{tag}", "eval.py", "--agents", "dqn", "--classes", cls,
            "--dqn-dir", models, "--dqn-seed", seed, "--max-time", config["max_time"],
            "--chooser", config["chooser"], "--out", dest)
    result = metrics(dest / "games.csv", cls, seed, mode)
    if not eval_done.exists():
        eval_done.touch()
    return result


def report(rows, failures):
    progress = sum(r["mode"] in MODES for r in rows)
    lines = ["# 관측 정보에 따른 이동 성능", "", f"B·C 최종 평가 {progress}/24개 완료 · 실패 {len(failures)}개", "",
             "모델당 1,000만 스텝 이후 진행 중인 판까지 마무리했다. 시드별 최종 모델은 동일한 100판으로 평가한다. "
             "A와 D는 기존 1,000만 비교 실험의 최종 평가를 사용한다.", "",
             "| 마법사 | 실험 | 학습 시드 | 생존 시간 평균 ± 표준편차 | 5분 완주 | 평균 처치 | 평균 레벨 |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for c, name in enumerate(CLASS_NAMES):
        for mode, label in LABELS.items():
            group = [r for r in rows if r["cls"] == c and r["mode"] == mode]
            prefix = f"| {name} | {mode} · {label} | {len(group)}/3 |"
            if len(group) < 3:
                lines.append(prefix + " — | — | — | — |")
                continue
            t = [r["seconds"] for r in group]
            n = sum(r["clears"] for r in group)
            lines.append(prefix + f" {mean(t):.2f} ± {stdev(t):.2f}초 | {n}/300 ({n/300:.2%}) "
                         f"| {mean(r['kills'] for r in group):.1f} | {mean(r['level'] for r in group):.2f} |")
    if failures:
        lines.extend(["", "## 실패한 실행", *failures])
    with (OUT / "by-seed.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["cls"], r["mode"], r["seed"])))
    (OUT / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    if (ALIVE_REWARD, DEATH_REWARD) != (0.01, -1.0):
        raise ValueError("Environment rewards have changed")
    rows = [metrics(BASE / f"{agent}-seed{s}/games.csv", c, s, mode)
            for mode, agent in (("A", "q"), ("D", "dqn")) for c in range(4) for s in SEEDS]
    for mode in MODES:
        (OUT / mode).mkdir(parents=True, exist_ok=True)
    jobs = [(m, c, s) for s in SEEDS for c in range(4) for m in MODES]
    failures = []
    report(rows, failures)
    print("Queue:", jobs, flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks = {pool.submit(experiment, *j): j for j in jobs}
        for task in as_completed(tasks):
            try:
                result = task.result()
            except Exception as exc:
                failures.append(f"{tasks[task]} {exc!r}")
                print("FAILED", failures[-1], flush=True)
            else:
                rows.append(result)
                print("Evaluated", result, flush=True)
            report(rows, failures)
    if failures:
        raise RuntimeError(failures)
    print("Finished", OUT / "comparison.md", flush=True)


if __name__ == "__main__":
    main()
