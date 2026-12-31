"""파동술사의 최종 평가를 확인한 뒤 효과가 재현되면 나머지 마법사를 학습한다."""
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from statistics import mean

from compare_reward import BASE, OUT, SEEDS, experiment, summarize_games
from survivor_rl.env import CLASS_NAMES

DEST = OUT / "expansion"


def qualifies(base, level):
    if set(base) != set(SEEDS) or set(level) != set(SEEDS):
        raise ValueError("All three paired training seeds are required")
    return sum(level.values()) > sum(base.values()) and sum(level[s] > base[s] for s in SEEDS) >= 2


def report(rows, status):
    lines = ["# 레벨업 보상 확대 실험", "", status, "",
             "파동술사의 같은 평가 시드 100판씩을 비교한다. 총 완주 수가 늘고 세 학습 시드 중 둘 이상에서 "
             "완주 수가 증가하면 다른 세 마법사도 학습한다. 실험 확대 기준이며 통계적 유의성을 뜻하지 않는다.", "",
             "| 마법사 | 레벨 보상 | 완주 수 (시드 0·1·2) | 완주율 | 평균 생존 | 평균 레벨 | 평균 처치 |",
             "|---|---|---|---:|---:|---:|---:|"]
    for c, name in enumerate(CLASS_NAMES):
        for key, label in (("base", "없음"), ("level", "+0.1")):
            group = sorted((r for r in rows if r["cls"] == c and r["variant"] == key),
                           key=lambda r: r["seed"])
            if not group:
                continue
            if len(group) < 3:
                lines.append(f"| {name} | {label} | 평가 {len(group)}/3 | — | — | — | — |")
                continue
            clears = [r["clears"] for r in group]
            lines.append(f"| {name} | {label} | {' · '.join(map(str, clears))} | {sum(clears)/300:.2%} "
                         f"| {mean(r['seconds'] for r in group):.2f}초 | {mean(r['level'] for r in group):.2f} "
                         f"| {mean(r['kills'] for r in group):.1f} |")
    (DEST / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if rows:
        with (DEST / "by-seed.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main():
    DEST.mkdir(exist_ok=True)
    rows = []
    for label, folder in (("base", BASE), ("level", OUT / "level")):
        for seed in SEEDS:
            rows.append(dict(cls=0, **summarize_games(folder / f"dqn-seed{seed}", 0, label, seed)))
    counts = [{r["seed"]: r["clears"] for r in rows if r["variant"] == v} for v in ("base", "level")]
    print("Pulse clears", counts, flush=True)
    if not qualifies(*counts):
        report(rows, "파동술사 평가 완료. 확대 기준에 미달해 추가 학습을 시작하지 않았다.")
        return
    for cls in range(1, 4):
        for seed in SEEDS:
            rows.append(dict(cls=cls, **summarize_games(BASE / f"dqn-seed{seed}", cls, "base", seed)))
    (DEST / "runs").mkdir(exist_ok=False)
    report(rows, "확대 기준 충족. 다른 세 마법사 학습 중.")
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {}
        for cls in range(1, 4):
            (DEST / "runs" / f"class{cls}" / "level").mkdir(parents=True)
        for seed in SEEDS:
            for cls in range(1, 4):
                root = DEST / "runs" / f"class{cls}"
                tasks[pool.submit(experiment, "level", seed, cls, root)] = cls
        failures = []
        for task in as_completed(tasks):
            try:
                result = task.result()
            except Exception as exc:
                failures.append(str(exc))
                print("FAILED", exc, flush=True)
            else:
                rows.append(dict(cls=tasks[task], **result))
                print(rows[-1], flush=True)
            report(rows, f"추가 모델 평가 {len(rows)-15}/9개 완료. 오류 {len(failures)}개.")
        if failures:
            raise RuntimeError(failures)


if __name__ == "__main__":
    main()
