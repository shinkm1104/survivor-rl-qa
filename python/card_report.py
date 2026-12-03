"""카드 선택 분석: eval.py --upgrades로 만든 games.csv를 읽어 선택 방식별로 무엇을 골랐는지 요약한다.

uv run python card_report.py ../results/cards-rule ../results/cards-random
"""
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

from survivor_rl.env import CLASS_NAMES

STATS = ["damage", "rate", "radius", "life", "hp", "speed"]


def load(folder):
    with open(Path(folder) / "games.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def picks(row):
    """[(level, picked_id, [offered ids])] with rarity stripped."""
    out = []
    for c in filter(None, row.get("choices", "").split(",")):
        level, picked, offered = c.split("|")
        out.append((int(level), picked.split(":")[0], [o.split(":")[0] for o in offered.split("/")]))
    return out


def report(folder):
    rows = load(folder)
    print(f"\n## {folder}")
    by = defaultdict(list)
    for r in rows:
        by[(r["agent"], int(r["class"]))].append(r)
    for (agent, cls), rs in sorted(by.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        offered, chosen = Counter(), Counter()
        infusions, scrolls = Counter(), Counter()
        for r in rs:
            for _, p, offs in picks(r):
                if p in STATS:
                    chosen[p] += 1
                    offered.update(o for o in offs if o in STATS)
            infusions.update(filter(None, r["infusions"].split(",")))
            scrolls.update(filter(None, r["owned"].split(",")))
        t = sum(float(r["time"]) for r in rs) / len(rs)
        clear = sum(float(r["time"]) >= 299.999 for r in rs) / len(rs)
        stat = " ".join(f"{s}:{chosen[s]}/{offered[s]}" for s in STATS if offered[s])
        print(f"{CLASS_NAMES[cls]} {agent:6s} {t:5.0f}s {clear*100:3.0f}% | 고름/제시 {stat}")
        print(f"    속성 {dict(infusions.most_common(4))}  두루마리 {dict(scrolls.most_common(4))}")


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        report(folder)
