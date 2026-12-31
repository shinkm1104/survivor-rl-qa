"""From the repository root: uv run --no-project --with matplotlib python python/dqn_curves.py"""
import csv
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "results/compare-dqn-10m"
IMG = ROOT / "docs/img"
NAMES = ["파동술사", "마탄술사", "바위술사", "박수술사"]
X = np.arange(1, 21) * 0.5


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def curves(agent, field="val_mean_time"):
    values = np.empty((4, 3, len(X)))
    for c in range(4):
        for seed in range(3):
            path = (EXP / f"models/curve_class{c}_seed{seed}.csv" if agent == "dqn" else
                    ROOT / f"results/q-learning-steps/curve_class{c}_base_seed{seed}.csv")
            records = {int(r["steps"]): float(r[field]) for r in read(path)}
            values[c, seed] = [records[int(step * 1e6)] for step in X]
    assert np.isfinite(values).all()
    return values


def games(agent, field="time"):
    values = np.empty((4, 3, 100))
    for seed in range(3):
        rows = read(EXP / f"{agent}-seed{seed}/games.csv")
        assert len(rows) == 400
        for c in range(4):
            group = sorted((r for r in rows if int(r["class"]) == c), key=lambda r: int(r["seed"]))
            assert [int(r["seed"]) for r in group] == list(range(900000, 900100))
            assert all((float(r["time"]) >= 299.999) == (r["dead"] == "False") for r in group)
            values[c, seed] = [float(r[field]) for r in group]
    return values


def summarize():
    np.set_printoptions(precision=2, suppress=True)
    for agent in ("dqn", "q"):
        print(agent)
        v = curves(agent)
        for c, a in enumerate(v):
            prev, last = a[:, -8:-4], a[:, -4:]
            print(c, "mean", a.mean(0))
            print("early/late", prev.mean(), last.mean(), "delta", last.mean()-prev.mean(),
                  "sd", last.std(0, ddof=1).mean(), "seed deltas", (last-prev).mean(1),
                  "window sd", last.mean(1).std(ddof=1))
            print("last", last)
        print("clear %", curves(agent, "val_clear_rate").mean(1)[:, -8:]*100)
        times = games(agent)
        for a in [*times, times]:
            print("mean median and counts", round(a.mean(),2), round(np.median(a),2),
                  [(a >= t).sum().item() for t in (60, 90, 120, 150, 180, 210, 240, 270, 299.999)])
        print("seed totals", (times >= 299.999).sum((0, 2)))
        print("kills", games(agent, "kills").mean((1, 2)), "level", games(agent, "level").mean((1, 2)))
        print("area", [np.clip(times-t, 0, 60).mean().round(2) for t in range(0,300,60)])
        mask = (times[0] >= 90) & (times[0] < 120)
        print("class 0 at 90-120s", mask.sum(), times[0][mask].mean(),
              games(agent, "level")[0][mask].mean(), games(agent, "kills")[0][mask].mean())


BLUE, AMBER, INK, MUTED = "#1260B5", "#BA5412", "#152C42", "#486074"


def style(ax):
    ax.grid(axis="y", color="#DFE6ED", linewidth=.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=6, colors=MUTED, labelsize=10)
    for spine in ax.spines.values():
        spine.set_visible(False)


def heading(fig, title, subtitle, legend):
    fig.text(.06, .94, title, fontsize=19, weight="bold", color=INK)
    fig.text(.06, .89, subtitle, fontsize=11, color=MUTED)
    fig.legend(handles=legend, loc="upper right", bbox_to_anchor=(.97, .99),
               ncol=len(legend), frameon=False, handlelength=1.8, columnspacing=1.2)


def plot_learning(plt, line, clear=False):
    field = "val_clear_rate" if clear else "val_mean_time"
    scale = 100 if clear else 1
    dqn, q = [curves(a, field) * scale for a in ("dqn", "q")]
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.5))
    fig.subplots_adjust(left=.065, right=.965, top=.81, bottom=.115, wspace=.16, hspace=.43)
    handles = [line([], [], color=BLUE, lw=2.8, label="DQN"),
               line([], [], color=AMBER, ls="--", lw=2.2, label="Q-learning"),
               line([], [], color=INK, ls="none", marker="D", label="DQN 최종 저장")]
    heading(fig, "마법사별 학습 곡선  /  " + ("5분 완주율 (%)" if clear else "평균 생존 시간 (초)"),
            "50만 스텝마다 같은 100판으로 검증  ·  선은 학습 시드 3개의 평균, 파란 영역은 DQN 시드 최솟값~최댓값", handles)
    for c, ax in enumerate(axes.flat):
        style(ax)
        data = dqn[c]
        last = np.array([float(read(EXP / f"models/curve_class{c}_seed{s}.csv")[-1][field])
                         for s in range(3)]) * scale
        ax.fill_between(X, data.min(0), data.max(0), color=BLUE, alpha=.12, lw=0)
        ax.plot(X, q[c].mean(0), color=AMBER, lw=1.8, ls="--")
        ax.plot(X, data.mean(0), color=BLUE, marker="o", ms=3.6, lw=2.1)
        ax.axvline(10.56, color="#BCC8D3", lw=.9)
        ax.plot(11.06, last.mean(), marker="D", ms=5.5, color=INK, clip_on=False)
        ax.set_title(NAMES[c], loc="left", fontsize=14, weight="bold", pad=11, color=INK)
        ax.set_xticks([.5, 2, 4, 6, 8, 10, 11.06], ["50", "200", "400", "600", "800", "1,000", "저장"])
        ax.set_xlim(.35, 11.45)
        top = max(10, 5*np.ceil(max(dqn.max(), q.mean(1).max())/5)) if clear else 180
        ax.set_yticks(np.linspace(0, top, 6 if clear else 7))
        ax.set_ylim(0, top + .2 if clear else top)
    fig.text(.06, .032, "가로축  학습 스텝 (만)     |     저장은 1,000만 스텝 이후 진행 중이던 판까지 마친 시점이며, 가로 간격은 표시를 위해 넓혔다.", color=MUTED, fontsize=10)
    fig.savefig(IMG / ("dqn-clear.png" if clear else "dqn-learning.png"), dpi=150)
    plt.close(fig)


def plot_survival(plt, line):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.9), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.subplots_adjust(left=.067, right=.96, top=.765, bottom=.17, wspace=.2)
    heading(fig, "시간에 따라 몇 판이 살아남았나", "최종 평가  ·  알고리즘당 1,200판  ·  마법사 4명 × 학습 시드 3개 × 평가 시드 100개",
            [line([], [], color=BLUE, lw=2.8, label="DQN"), line([], [], color=AMBER, lw=2.4, ls="--", label="Q-learning")])
    for i, ax in enumerate(axes):
        style(ax)
        ax.set_title(["전체 구간  /  생존 비율 (%)", "후반 확대  /  생존 판 수"][i], loc="left", pad=13,
                     color=INK, fontsize=13, weight="bold")
        for agent, color, ls in [("q", AMBER, "--"), ("dqn", BLUE, "-")]:
            a = np.minimum(games(agent).ravel(), 300)
            x = np.unique(np.r_[0, a, 300])
            y = len(a) - np.searchsorted(np.sort(a), x)
            ax.step(x, y if i else y / 12, where="pre", color=color, ls=ls, lw=2)
            if i:
                ax.text(302, y[-1], f"{y[-1]}판", color=color, weight="bold", va="center")
        ax.set_xticks(range(180, 301, 30) if i else range(0, 301, 60))
        ax.set_xlim((180, 316) if i else (0, 300))
        ax.set_ylim(0, 115 if i else 104)
        ax.set_xlabel("경과 시간 (초)", color=MUTED, labelpad=8)
    fig.savefig(IMG / "dqn-survival.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import font_manager, pyplot as plt
    from matplotlib.lines import Line2D
    plt.rcParams["font.family"] = next(f for f in ["Malgun Gothic", "AppleGothic", "Noto Sans CJK KR"]
                                        if f in font_manager.get_font_names())
    summarize()
    plot_learning(plt, Line2D)
    plot_learning(plt, Line2D, clear=True)
    plot_survival(plt, Line2D)
