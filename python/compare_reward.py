"""파동술사 보상 비교. python 폴더에서 uv run --extra dqn python compare_reward.py"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from statistics import mean, stdev

from compare_gamma import BASE, SEEDS, SETTINGS, measure, read, run

OUT = BASE.parent / "pulse-reward-10m"
VARIANTS = {"level": (0.1, 0.0)}


def experiment(variant, seed, cls=0, root=OUT):
    folder = root / variant
    level, kill = VARIANTS[variant]
    options = []
    for key, value in dict(SETTINGS, cls=cls).items():
        options.extend(["--class" if key == "cls" else "--" + key.replace("_", "-"), value])
    run(folder, f"train-seed{seed}", "train_dqn.py", *options, "--seed", seed, "--gamma", 0.99,
        "--level-bonus", level, "--kill-bonus", kill, "--out", folder / "models")
    curve = read(folder / "models" / f"curve_class{cls}_seed{seed}.csv")
    steps = {int(r["steps"]) for r in curve}
    if not set(range(SETTINGS["eval_every"], SETTINGS["steps"]+1, SETTINGS["eval_every"])) <= steps:
        raise RuntimeError(f"Missing checkpoints in {folder}, seed {seed}")
    for step in steps:
        path = folder / "models/checkpoints" / f"step_{step:08d}" / f"dqn_class{cls}_seed{seed}.pt"
        if not path.stat().st_size:
            raise ValueError(f"Empty checkpoint: {path}")
    dest = folder / f"dqn-seed{seed}"
    run(folder, f"eval-seed{seed}", "eval.py", "--agents", "dqn", "--classes", cls,
        "--dqn-dir", folder / "models", "--dqn-seed", seed, "--max-time", 300,
        "--chooser", "random", "--out", dest)
    return summarize_games(dest, cls, variant, seed)


def summarize_games(dest, cls, variant, seed):
    games = [r for r in read(dest / "games.csv") if int(r["class"]) == cls and r["agent"] == "dqn"]
    if sorted(int(r["seed"]) for r in games) != list(range(900000, 900100)):
        raise ValueError(f"Unexpected evaluation seeds: {dest}")
    times = [float(r["time"]) for r in games]
    return dict(variant=variant, seed=seed, seconds=mean(times), clears=sum(t >= 299.999 for t in times),
                kills=mean(float(r["kills"]) for r in games), level=mean(float(r["level"]) for r in games))


def report(rows):
    with (OUT / "by-seed.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["variant"], r["seed"])))
    lines = ["# 파동술사 보상 실험", "",
             "할인율 0.99 · 시드별 1,000만 스텝 · 최종 모델별 동일한 100판 · 기존 생존 보상 유지",
             "", "| 추가 보상 | 평균 생존 ± 시드 표준편차 | 완주 | 평균 처치 | 평균 레벨 |",
             "|---|---:|---:|---:|---:|"]
    for name, (level, kill) in {"base": (0, 0), **VARIANTS}.items():
        label = "없음" if name == "base" else f"레벨당 +{level:g}, 처치당 +{kill:g}"
        group = [r for r in rows if r["variant"] == name]
        if len(group) < 3:
            lines.append(f"| {label} | 평가 {len(group)}/3 | — | — | — |")
            continue
        times = [r["seconds"] for r in group]
        clears = sum(r["clears"] for r in group)
        lines.append(f"| {label} | {mean(times):.2f} ± {stdev(times):.2f}초 | {clears}/300 ({clears/300:.2%}) "
                     f"| {mean(r['kills'] for r in group):.1f} | {mean(r['level'] for r in group):.2f} |")
    (OUT / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rows = []
    for seed in SEEDS:
        stats = measure("0.99", seed)
        del stats["gamma"]
        rows.append(dict(variant="base", **stats))
    OUT.mkdir(exist_ok=False)
    for name in VARIANTS:
        (OUT / name).mkdir()
    report(rows)
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [pool.submit(experiment, name, s) for name in VARIANTS for s in SEEDS]
        for job in as_completed(jobs):
            rows.append(job.result())
            report(rows)
            print(rows[-1], flush=True)


if __name__ == "__main__":
    main()
