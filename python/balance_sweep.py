"""밸런스 수치 실험: 빌드 폴더의 balance.json만 바꿔 가며 베이스라인 봇을 다시 잰다(빌드 불필요).

uv run python balance_sweep.py --class 1 --set damage=12 --set damage=14 fireRate=1.0
  --set 하나가 실험 한 줄이다. key=value는 그 마법사의 spells 항목, 그 외 최상위 키는 top.key=value.
원래 balance.json은 끝나면 되돌린다. 결과는 ../results/balance-sweep/class<N>.md에 이어 붙인다.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from survivor_rl import bots
from survivor_rl.env import CLASS_NAMES, ROOT, SurvivorEnv, run_episodes

BUILD_JSON = ROOT / "Builds" / "Windows" / "SurvivorLab_Data" / "StreamingAssets" / "balance.json"
AGENTS = ["still", "random", "flee", "kite"]


def apply(balance, cls, changes):
    b = json.loads(json.dumps(balance))
    for change in changes:
        key, value = change.split("=")
        if key.startswith("top."):
            b[key[4:]] = float(value)
        else:
            b["spells"][cls][key] = float(value)
    return b


def measure(cls, max_time, games):
    jobs = [(cls, s) for s in range(900000, 900000 + games)]
    cells = []
    with SurvivorEnv(num_envs=40, max_time=max_time) as env:
        for name in AGENTS:
            rows = run_episodes(env, bots.BOTS[name](), jobs)
            t = np.array([r["time"] for r in rows])
            cells.append(f"{t.mean():.0f}초 / {np.mean(t >= max_time - 1e-3) * 100:.0f}%")
    return cells


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", type=int, required=True)
    ap.add_argument("--set", nargs="*", action="append", default=[], help="한 실험의 변경 목록 (key=value ...)")
    ap.add_argument("--baseline", action="store_true", help="변경 없는 현재 값도 잰다")
    ap.add_argument("--max-time", type=float, default=300)
    ap.add_argument("--games", type=int, default=40, help="평가 시드 수 (900000부터)")
    args = ap.parse_args()

    original = BUILD_JSON.read_text(encoding="utf-8")
    balance = json.loads(original)
    experiments = ([[]] if args.baseline else []) + args.set
    out = ROOT / "results" / "balance-sweep" / f"class{args.cls}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        out.write_text(f"# {CLASS_NAMES[args.cls]} 수치 실험 (카드 무작위, 평균 생존 / 5분 생존율, 40판)\n\n"
                       "| 변경 | " + " | ".join(AGENTS) + " |\n|---|" + "---:|" * len(AGENTS) + "\n", encoding="utf-8")
    try:
        for changes in experiments:
            BUILD_JSON.write_text(json.dumps(apply(balance, args.cls, changes), ensure_ascii=False, indent=2),
                                  encoding="utf-8")
            cells = measure(args.cls, args.max_time, args.games)
            line = f"| {' '.join(changes) or '현재 값'}{'' if args.games == 40 else f' ({args.games}판)'} | " + " | ".join(cells) + " |"
            print(line, flush=True)
            with open(out, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    finally:
        BUILD_JSON.write_text(original, encoding="utf-8")


if __name__ == "__main__":
    main()
