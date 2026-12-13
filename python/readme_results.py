"""README의 결과 표와 그래프(SVG)를 q_report.py가 만든 report.json에서 다시 만든다.

uv run python readme_results.py --report ../results/step2-q-steps/report.json
  -> ../docs/img/q-curves.svg, ../docs/img/q-states.svg
  -> ../README.md의 <!-- results:start --> ... <!-- results:end --> 사이를 교체
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np

NAMES = ["파동술사", "마탄술사", "바위술사", "박수술사"]
STATES = ["base", "orb", "enemy2"]
LABEL = {"base": "기본 648", "orb": "+구슬 방향 3,240", "enemy2": "+두 번째 적 방향 2,592"}
NAME_ONLY = {"base": "기본", "orb": "+구슬 방향", "enemy2": "+두 번째 적 방향"}
SHORT = {"base": "기본", "orb": "구슬", "enemy2": "두번째적"}
COLOR = {"base": "#2563eb", "orb": "#d97706", "enemy2": "#16a34a"}
BOTS = [("still", "정지 봇"), ("random", "무작위 봇"), ("flee", "도주 봇"), ("kite", "회피+사냥 봇")]
MILESTONES = [5_000_000, 10_000_000, 15_000_000, 20_000_000]
WINDOW = 4  # 이동 지점 앞의 검증 점 4개(200만 스텝) 평균. 점 하나는 흔들림이 크다
FONT = "font-family=\"'Malgun Gothic','Apple SD Gothic Neo','Noto Sans CJK KR',sans-serif\""


def grid(run):
    """검증 점을 50만 스텝 격자(k번째)에 맞춘다. 스텝이 조금 넘쳐 기록돼도(500,006 등) 같은 격자로 본다.
    같은 격자에 점이 둘이면(끝 지점 중복) 앞의 것을 쓴다."""
    out = {}
    for s, v in zip(run["steps"], run["val_mean_time"]):
        k = round(s / 500_000)
        if abs(s - k * 500_000) < 100_000 and k not in out:
            out[k] = v
    return out


def milestone_value(run, step):
    g = grid(run)
    ks = [k for k in sorted(g) if k * 500_000 <= step]
    return float(np.mean([g[k] for k in ks[-WINDOW:]]))


def svg_curves(report):
    runs = {(r["class"], r["state"]): r for r in report["runs"]}
    w, h, pw, ph, left, top = 920, 640, 380, 220, 70, 60
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" {FONT} font-size="12">',
           f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           f'<text x="{w / 2}" y="26" text-anchor="middle" font-size="16" font-weight="bold" fill="#111">학습 곡선: 검증 평균 생존 시간 (학습 시드 3개 평균)</text>']
    for i, name in enumerate(NAMES):
        ox, oy = left + (i % 2) * (pw + 70), top + (i // 2) * (ph + 80)
        ys = [v for st in STATES for v in runs[(i, st)]["val_mean_time"]]
        kite = report["final"]["kite"][str(i)]["mean_time"] if "kite" in report["final"] else None
        ymax = max(ys + ([kite] if kite else [])) * 1.1
        xmax = max(grid(runs[(i, "base")])) * 500_000

        def X(s):
            return ox + s / xmax * pw

        def Y(v):
            return oy + ph - v / ymax * ph
        out.append(f'<text x="{ox + pw / 2}" y="{oy - 10}" text-anchor="middle" font-weight="bold" fill="#111">{name}</text>')
        out.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="none" stroke="#999"/>')
        for t in range(0, int(ymax) + 1, 50):
            out.append(f'<line x1="{ox}" x2="{ox + pw}" y1="{Y(t)}" y2="{Y(t)}" stroke="#e5e7eb"/>'
                       f'<text x="{ox - 6}" y="{Y(t) + 4}" text-anchor="end" fill="#444">{t}</text>')
        for m in range(0, int(xmax) + 1, 5_000_000):
            out.append(f'<text x="{X(m)}" y="{oy + ph + 16}" text-anchor="middle" fill="#444">{m // 1_000_000}M</text>')
        if kite:
            out.append(f'<line x1="{ox}" x2="{ox + pw}" y1="{Y(kite)}" y2="{Y(kite)}" stroke="#6b7280" stroke-dasharray="5 4"/>'
                       f'<text x="{ox + pw - 4}" y="{Y(kite) - 4}" text-anchor="end" fill="#6b7280">회피+사냥 봇 {kite:.0f}초</text>')
        for st in STATES:
            r = runs[(i, st)]
            pts = " ".join(f"{X(k * 500_000):.1f},{Y(v):.1f}" for k, v in sorted(grid(r).items()))
            out.append(f'<polyline points="{pts}" fill="none" stroke="{COLOR[st]}" stroke-width="1.8"/>')
    ly = h - 22
    for k, st in enumerate(STATES):
        x = 170 + k * 250
        out.append(f'<line x1="{x}" x2="{x + 24}" y1="{ly}" y2="{ly}" stroke="{COLOR[st]}" stroke-width="3"/>'
                   f'<text x="{x + 30}" y="{ly + 4}" fill="#111">{LABEL[st]}</text>')
    out.append(f'<text x="{w / 2}" y="{h - 4}" text-anchor="middle" fill="#666">가로축: 학습 스텝, 세로축: 초</text>')
    out.append("</svg>")
    return "\n".join(out)


def svg_states(report):
    w, h, left, top, pw, ph = 920, 420, 70, 60, 800, 270
    cols = ["q-base", "q-orb", "q-enemy2", "kite"]
    cname = {"q-base": "기본 648", "q-orb": "+구슬 3,240", "q-enemy2": "+두 번째 적 2,592", "kite": "회피+사냥 봇"}
    colr = {"q-base": COLOR["base"], "q-orb": COLOR["orb"], "q-enemy2": COLOR["enemy2"], "kite": "#9ca3af"}
    ymax = max(report["final"][c][str(i)]["mean_time"] for c in cols for i in range(4)) * 1.1
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" {FONT} font-size="12">',
           f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           f'<text x="{w / 2}" y="26" text-anchor="middle" font-size="16" font-weight="bold" fill="#111">상태(표) 크기별 최종 평균 생존 시간 (초)</text>']
    for t in range(0, int(ymax) + 1, 50):
        y = top + ph - t / ymax * ph
        out.append(f'<line x1="{left}" x2="{left + pw}" y1="{y}" y2="{y}" stroke="#e5e7eb"/>'
                   f'<text x="{left - 6}" y="{y + 4}" text-anchor="end" fill="#444">{t}</text>')
    group = pw / 4
    bw = group / 5.2
    for i, name in enumerate(NAMES):
        gx = left + i * group
        out.append(f'<text x="{gx + group / 2}" y="{top + ph + 20}" text-anchor="middle" fill="#111">{name}</text>')
        for k, c in enumerate(cols):
            v = report["final"][c][str(i)]["mean_time"]
            x = gx + group * 0.1 + k * bw * 1.2
            y = top + ph - v / ymax * ph
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{top + ph - y:.1f}" fill="{colr[c]}"/>'
                       f'<text x="{x + bw / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" fill="#111">{v:.0f}</text>')
    for k, c in enumerate(cols):
        x = 130 + k * 190
        out.append(f'<rect x="{x}" y="{h - 34}" width="14" height="14" fill="{colr[c]}"/>'
                   f'<text x="{x + 20}" y="{h - 22}" fill="#111">{cname[c]}</text>')
    out.append("</svg>")
    return "\n".join(out)


def sgn(x):
    r = round(float(x))
    return "0" if r == 0 else f"{r:+d}"


def pct(x):
    return f"{x * 100:.0f}%"


def build_markdown(report):
    runs = {(r["class"], r["state"]): r for r in report["runs"]}
    fin = report["final"]
    n_games = {a: fin[a]["0"]["n"] for a in fin}
    bot_n = n_games.get("kite", 0)
    q_n = n_games.get("q-base", 0)
    L = []
    D = ["# 2단계 결과 상세 표", "",
         "README 결과 요약의 근거가 되는 표와 그래프 데이터입니다. `python/readme_results.py`가 `results/step2-q-steps/report.json`에서 만듭니다. 설정과 해석은 [2단계 문서](02-q-learning.md)에 있습니다.", ""]

    L += ["### 봇 결과", "",
          "학습하지 않는 규칙 기반 봇 4개입니다. 모두 에이전트와 같은 관측을 보고 같은 행동 9개를 씁니다. 이후 학습 에이전트가 넘어야 하는 기준선입니다.", "",
          "| 봇 | 정책 |", "|---|---|",
          "| 정지 봇 | 가만히 서 있습니다. 공격은 자동이라 몰려오는 적을 맞기만 합니다 |",
          "| 무작위 봇 | 매 스텝 정지 + 8방향 중 하나를 무작위로 고릅니다 |",
          "| 도주 봇 | 가장 가까운 적의 반대 방향으로 계속 달아납니다 |",
          "| 회피+사냥 봇 | 반경 7 안 적마다 거리의 역수(1÷거리)를 더해 위협으로 삼습니다. 합이 0.6 이상이면 가까운 적일수록 강하게 밀려나는 쪽으로 달아나면서 아레나 중앙 쪽으로 옆으로 돌고 벽을 피합니다. 0.6 미만이면 가장 가까운 경험치 구슬로 갑니다 |", "",
          f"평균 생존 시간 / 5분 생존율. 레벨업 카드 무작위, 평가 시드 {bot_n}판.", "",
          "| 봇 | " + " | ".join(NAMES) + " |", "|---|" + "---:|" * 4]
    for key, label in BOTS:
        L.append(f"| {label} | " + " | ".join(f"{fin[key][str(i)]['mean_time']:.0f}초 / {pct(fin[key][str(i)]['clear_rate'])}" for i in range(4)) + " |")
    L += ["", "- 회피+사냥 봇의 5분 생존율을 마법사 넷 모두 15\\~25%에 두는 것이 밸런스 목표입니다([밸런스 기록](docs/rl/balance.md)).",
          "- 바위술사 정지 봇은 움직여야 바위가 생기는 구조라 12초에 죽습니다(설계).", ""]

    L += ["### Tabular Q-learning (표 기반)", "",
          "상태 × 행동 칸마다 \"이 상황에서 이 행동의 가치\"를 적어 두는 표를 직접 채우는 방식입니다. 표가 작아서 어떤 정보를 쓰고 어떻게 한계에 부딪히는지가 그대로 보입니다. [2단계 결과 전문](docs/rl/02-q-learning.md)", "",
          "- 상태는 648개입니다: 가장 가까운 적의 방향 8 × 거리 3 × 벽 근처 9 × 체력 3. 가까운 적 하나만 보고 나머지 적과 경험치 구슬은 버립니다. [구간 설명](docs/rl/results-detail.md)",
          "- 그 한계가 병목인지 확인하려고 정보를 더한 변형 2개(+구슬 방향, +두 번째 적 방향)를 같이 돌렸습니다.", ""]

    D += ["## 왜 상태가 648개인가", "",
          "30개짜리 연속 관측은 표에 넣을 수 없어서 구간으로 나눕니다. 기본 상태는 이전 버전의 구성을 그대로 쓴 것입니다.", "",
          "| 값 | 구간 | 개수 |", "|---|---|---:|",
          "| 가장 가까운 적의 방향 | 8방향 | 8 |", "| 가장 가까운 적의 거리 | 가까움 / 중간 / 멂 | 3 |",
          "| 벽 근처 | 가로(왼쪽, 없음, 오른쪽) × 세로(아래, 없음, 위) | 9 |", "| 체력 | 낮음 / 중간 / 높음 | 3 |",
          "| **합계** | 8 × 3 × 9 × 3 | **648** |", "",
          "- 648 × 행동 9개 = 5,832칸입니다. 표가 이보다 크면 학습 중 한 번도 방문하지 못하는 칸이 늘어납니다.",
          "- 구간 경계값은 봇 플레이를 보고 정한 값이 아닙니다.", ""]

    L += ["#### 학습량을 늘렸을 때", "",
          "처음에는 마법사당 **1,000만 스텝**으로 학습했습니다. 12개 조합(마법사 4 × 상태 3) 중 3개가 끝까지 오르고 있어서 **36개 실행 전부를 2,000만 스텝으로 늘렸습니다.** 2,000만에서는 같은 기준에 걸리는 조합이 없어 더 늘리지 않았습니다.", "",
          f"검증 평균 생존 시간(초)입니다. 점 하나는 흔들려서 각 지점은 직전 {WINDOW}개 점(200만 스텝) 평균이고, 마법사 네 명을 평균했습니다.", "",
          "| 상태 | 500만 | 1,000만 | 1,500만 | 2,000만 | 500만→1,000만 | 1,000만→1,500만 | 1,500만→2,000만 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    per_mage = {}
    for st in STATES:
        vals = [[milestone_value(runs[(c, st)], m) for m in MILESTONES] for c in range(4)]
        per_mage[st] = vals
        avg = np.mean(vals, axis=0)
        d = np.diff(avg)
        L.append(f"| {LABEL[st]} | " + " | ".join(f"{v:.0f}" for v in avg) + " | " + " | ".join(sgn(x) for x in d) + " |")
    L += [""]
    D += ["## 마법사별 학습량 표", "", "검증 평균 생존 시간(초), 직전 4개 점 평균.", "", "| 마법사 | 상태 | 500만 | 1,000만 | 1,500만 | 2,000만 | 500만→1,000만 | 1,000만→1,500만 | 1,500만→2,000만 |", "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in range(4):
        for st in STATES:
            v = per_mage[st][c]
            d = np.diff(v)
            D.append(f"| {NAMES[c]} | {LABEL[st]} | " + " | ".join(f"{x:.0f}" for x in v) + " | " + " | ".join(sgn(x) for x in d) + " |")
    L += ["![학습 곡선](docs/img/q-curves.svg)", "", "[그래프 데이터 표](docs/rl/results-detail.md)", ""]
    D += ["", "## 학습 곡선 데이터", "", "50만 스텝마다 검증 평균 생존 시간(초), 시드 3개 평균.", ""]
    ks = sorted(grid(runs[(0, "base")]))
    head = "| 스텝 | " + " | ".join(f"{NAMES[c][:2]} {SHORT[st]}" for c in range(4) for st in STATES) + " |"
    D += [head, "|---|" + "---:|" * 12]
    for k in ks:
        row = [f"{grid(runs[(c, st)])[k]:.0f}" for c in range(4) for st in STATES]
        D.append(f"| {k * 0.5:g}M | " + " | ".join(row) + " |")

    L += ["#### 표를 키웠을 때", "",
          "기본 상태에 정보를 하나씩 더했습니다. 표가 커진 만큼 성능이 따라오는지, 학습 비용은 어떻게 변하는지 봅니다.", "",
          f"최종 평가 평균 생존 시간(초, 평가 시드 {q_n // 3 if q_n else 0}판 × 학습 시드 3개), 2,000만 스텝 기준입니다.", "",
          "| 상태 | 표 크기 | 네 마법사 평균 | 학습 시간 | 칸당 평균 방문 | 끝내 못 가 본 칸 |", "|---|---:|---:|---:|---:|---:|"]
    for st in STATES:
        rs = [runs[(c, st)] for c in range(4)]
        avg = np.mean([fin[f"q-{st}"][str(c)]["mean_time"] for c in range(4)])
        L.append(f"| {NAME_ONLY[st]} | {rs[0]['num_states']:,} | {avg:.0f}초 | {np.mean([r['train_seconds'] for r in rs]):.0f}초 | "
                 f"{np.mean([r['mean_visits_per_cell'] for r in rs]):,.0f}번 | {(1 - np.mean([r['visited_ratio'] for r in rs])) * 100:.0f}% |")
    kite_avg = np.mean([fin["kite"][str(c)]["mean_time"] for c in range(4)])
    L += [f"| (참고) 회피+사냥 봇 | | {kite_avg:.0f}초 | | | |", "",
          "![상태 크기별 성능](docs/img/q-states.svg)", ""]
    D += ["", "## 상태 크기별 최종 평가", "", "마법사별 평균 생존 시간 / 5분 생존율.", "",
          "| 에이전트 | " + " | ".join(NAMES) + " | 평균 |", "|---|" + "---:|" * 5]
    for key, label in [("q-base", "Q 기본 648"), ("q-orb", "Q +구슬 방향 3,240"), ("q-enemy2", "Q +두 번째 적 방향 2,592"), ("kite", "회피+사냥 봇")]:
        cells = [f"{fin[key][str(c)]['mean_time']:.0f}초 / {pct(fin[key][str(c)]['clear_rate'])}" for c in range(4)]
        D.append(f"| {label} | " + " | ".join(cells) + f" | {np.mean([fin[key][str(c)]['mean_time'] for c in range(4)]):.0f}초 |")
    return "\n".join(L), "\n".join(D) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default="../results/step2-q-steps/report.json")
    ap.add_argument("--readme", default="../README.md")
    ap.add_argument("--img", default="../docs/img")
    ap.add_argument("--detail", default="../docs/rl/results-detail.md")
    args = ap.parse_args()
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    img = Path(args.img)
    img.mkdir(parents=True, exist_ok=True)
    (img / "q-curves.svg").write_text(svg_curves(report), encoding="utf-8")
    (img / "q-states.svg").write_text(svg_states(report), encoding="utf-8")
    md, detail = build_markdown(report)
    Path(args.detail).write_text(detail, encoding="utf-8")
    readme = Path(args.readme)
    text = readme.read_text(encoding="utf-8")
    new = re.sub(r"(<!-- results:start -->\n).*?(<!-- results:end -->)", lambda m: m.group(1) + "\n" + md + "\n" + m.group(2), text, flags=re.S)
    if new == text and "<!-- results:start -->" not in text:
        raise SystemExit("README.md에 <!-- results:start --> / <!-- results:end --> 표시가 없습니다")
    readme.write_text(new, encoding="utf-8")
    print("README와 그래프를 갱신했습니다")


if __name__ == "__main__":
    main()
