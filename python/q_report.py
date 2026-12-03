"""Q-learning 재학습 결과 집계: train_q.py 학습 곡선과 최종 평가(eval.py)를 마법사 x 상태별로 요약한다.

uv run python q_report.py --curves ../results/q-learning-steps --final ../results/step2-q-steps
  -> <final>/report.md, <final>/report.json (아티팩트·문서용)
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from survivor_rl.env import CLASS_NAMES

STATES = ["base", "orb", "enemy2"]
STATE_LABEL = {"base": "기본 648", "orb": "+구슬 방향 3,240", "enemy2": "+두 번째 적 방향 2,592"}


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--curves", default="../results/q-learning-steps")
    ap.add_argument("--final", default="../results/step2-q-steps")
    args = ap.parse_args()
    curves_dir, final_dir = Path(args.curves), Path(args.final)

    curves = defaultdict(list)  # (cls, state) -> [rows per seed]
    for path in sorted(curves_dir.glob("curve_class*_*_seed*.csv")):
        _, cls, state, seed = path.stem.split("_")
        curves[(int(cls[5:]), state)].append([{k: float(v) for k, v in r.items() if v != ""} for r in read_csv(path)])

    final = defaultdict(list)  # (agent, cls) -> times
    for path in final_dir.glob("*/games.csv"):
        for r in read_csv(path):
            # Q runs live in folders like q-orb-seed1; merge the seeds of one state under "q-orb".
            agent = path.parent.name.rsplit("-seed", 1)[0] if r["agent"] == "q" else r["agent"]
            final[(agent, int(r["class"]))].append(float(r["time"]))

    def fmt(times):
        t = np.array(times)
        return {"mean_time": round(float(t.mean()), 1), "clear_rate": round(float(np.mean(t >= 299.999)), 3), "n": len(t)}

    report = {"classes": CLASS_NAMES, "states": STATE_LABEL, "runs": [], "final": {}}
    for (cls, state), seeds in sorted(curves.items()):
        last = [s[-1] for s in seeds]
        steps = [r["steps"] for r in seeds[0]]
        val = np.array([[r["val_mean_time"] for r in s[:len(steps)]] for s in seeds if len(s) >= len(steps)])
        report["runs"].append({
            "class": cls, "state": state, "seeds": len(seeds),
            "steps": steps,
            "val_mean_time": val.mean(axis=0).round(1).tolist(),
            "val_mean_time_sd": val.std(axis=0).round(1).tolist(),
            "final_val_mean_time": round(float(np.mean([r["val_mean_time"] for r in last])), 1),
            "final_val_clear_rate": round(float(np.mean([r["val_clear_rate"] for r in last])), 3),
            "episodes": int(np.mean([r["episodes"] for r in last])),
            "train_seconds": round(float(np.mean([r["train_seconds"] for r in last])), 0),
            "visited_ratio": round(float(np.mean([r["visited_states"] / r["num_states"] for r in last])), 3),
            "num_states": int(last[0]["num_states"]),
            "mean_visits_per_cell": round(float(np.mean([r["mean_visits_per_cell"] for r in last])), 1),
        })
    for (agent, cls), times in sorted(final.items()):
        report["final"].setdefault(agent, {})[cls] = fmt(times)

    (final_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["# Q-learning 재학습 요약 (마법사당 2,000만 스텝, 시드 3개 평균)", "",
             "## 학습 끝 검증 성적과 비용", "",
             "| 마법사 | 상태 | 검증 평균 생존 | 검증 5분 생존율 | 에피소드 | 학습 시간 | 방문한 칸 | 칸당 평균 방문 |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in report["runs"]:
        lines.append(f"| {CLASS_NAMES[r['class']]} | {STATE_LABEL[r['state']]} | {r['final_val_mean_time']}초 | "
                     f"{r['final_val_clear_rate'] * 100:.0f}% | {r['episodes']:,} | {r['train_seconds']:.0f}초 | "
                     f"{r['visited_ratio'] * 100:.0f}% | {r['mean_visits_per_cell']:,} |")
    if report["final"]:
        agents = list(report["final"])
        lines += ["", "## 최종 평가 (평가 시드 900000~, 평균 생존 / 5분 생존율)", "",
                  "| 에이전트 | " + " | ".join(CLASS_NAMES) + " |", "|---|" + "---:|" * 4]
        for a in agents:
            cells = [f"{report['final'][a][c]['mean_time']:.0f}초 / {report['final'][a][c]['clear_rate'] * 100:.0f}%"
                     if c in report["final"][a] else "" for c in range(4)]
            lines.append(f"| {a} | " + " | ".join(cells) + " |")
    (final_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
