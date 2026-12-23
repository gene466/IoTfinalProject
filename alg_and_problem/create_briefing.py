"""Build a readable 16:9 PDF speech deck from the recorded benchmark CSVs."""

from __future__ import annotations

import csv
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle

ROOT = Path(__file__).parent
RESULTS = ROOT / "testbed" / "results"
OUTPUT = ROOT / "route_optimization_briefing.pdf"
REGULAR = Path("C:/Windows/Fonts/msjh.ttc")
BOLD = Path("C:/Windows/Fonts/msjhbd.ttc")
BLUE, DARK, GRAY = "#2F6BFF", "#2B2B2B", "#6B6B6B"
GRID, PALE = "#E6EAF2", "#F7F9FC"


def read_csv(name: str) -> list[dict]:
    with (RESULTS / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def average(rows: list[dict], field: str, **filters: object) -> float:
    values = [
        float(row[field]) for row in rows
        if row[field] and all(str(row[key]) == str(value) for key, value in filters.items())
    ]
    return mean(values)


def text(ax, x: float, y: float, value: str, size: int, *,
         color: str = DARK, bold: bool = False, ha: str = "left") -> None:
    ax.text(x, y, value, fontsize=size, color=color,
            fontproperties=FontProperties(fname=str(BOLD if bold else REGULAR)),
            ha=ha, va="top", transform=ax.transAxes)


def rule(ax, x1: float, y1: float, x2: float, y2: float,
         color: str = GRID, width: float = 1) -> None:
    ax.plot([x1, x2], [y1, y2], color=color, lw=width,
            transform=ax.transAxes, clip_on=False)


def rect(ax, x: float, y: float, w: float, h: float, color: str) -> None:
    ax.add_patch(Rectangle((x, y), w, h, transform=ax.transAxes,
                           facecolor=color, edgecolor="none"))


def slide(title: str | None, section: str, number: int):
    fig, ax = plt.subplots(figsize=(16, 9))
    fig.patch.set_facecolor("white")
    ax.set_position([0, 0, 1, 1])
    ax.set(xlim=(0, 1), ylim=(0, 1), xticks=[], yticks=[])
    for spine in ax.spines.values():
        spine.set_visible(False)
    for x in (0.06, 0.36, 0.66, 0.94):
        rule(ax, x, 0.12, x, 0.88, GRID, 0.5)
    rule(ax, 0.06, 0.88, 0.94, 0.88)
    rule(ax, 0.06, 0.12, 0.94, 0.12)
    text(ax, 0.06, 0.965, f"SMART WASTE  /  {section}", 13, color=BLUE, bold=True)
    text(ax, 0.94, 0.965, f"{number:02d} / 10", 13, color=GRAY, ha="right")
    if title:
        text(ax, 0.06, 0.855, title, 36, bold=True)
    return fig, ax


def save(pdf: PdfPages, fig) -> None:
    pdf.savefig(fig)
    plt.close(fig)


def main() -> None:
    if not REGULAR.exists() or not BOLD.exists():
        raise FileNotFoundError("Microsoft JhengHei presentation fonts are required")
    baseline = read_csv("baseline.csv")
    pooled = read_csv("weight_pool_best.csv")
    plt.rcParams["pdf.fonttype"] = 42

    with PdfPages(OUTPUT, metadata={"Title": "垃圾車路徑演算法：問題與實驗", "Author": "IoTfinalProject"}) as pdf:
        # 01 — cover
        fig, ax = slide(None, "ROUTE OPTIMIZATION", 1)
        text(ax, 0.06, 0.77, "垃圾車該走哪條路？", 55, bold=True)
        text(ax, 0.06, 0.62, "問題定義、演算法與實驗結果", 32)
        rule(ax, 0.06, 0.50, 0.65, 0.50, BLUE, 3)
        text(ax, 0.06, 0.42, "單車・單趟清運  /  10、50、100 站點", 22, color=GRAY)
        text(ax, 0.94, 0.30, "03", 65, color=BLUE, bold=True, ha="right")
        text(ax, 0.94, 0.18, "秒求解期限", 20, ha="right")
        save(pdf, fig)

        # 02 — scenario
        fig, ax = slide("車已出發：選桶，然後排序", "SCENARIO", 2)
        nodes = [(0.14, 0.47, "起點"), (0.36, 0.65, "桶 A"), (0.48, 0.38, "桶 B"),
                 (0.66, 0.62, "桶 C"), (0.86, 0.46, "集中地")]
        for i, (x1, y1, _) in enumerate(nodes):
            for x2, y2, _ in nodes[i + 1:]:
                rule(ax, x1, y1, x2, y2, GRID, 1.2)
        for index, (x, y, label) in enumerate(nodes):
            ax.scatter([x], [y], s=650 if index in (0, 4) else 520,
                       color=DARK if index in (0, 4) else BLUE,
                       transform=ax.transAxes, zorder=3)
            text(ax, x, y - 0.055, label, 20, ha="center")
        text(ax, 0.08, 0.25, "完整圖：任兩站都可由底層導航抵達", 24, bold=True)
        text(ax, 0.08, 0.18, "每條邊同時記錄行駛時間與能耗", 20, color=GRAY)
        save(pdf, fig)

        # 03 — mathematical transformation
        fig, ax = slide("兩種選擇，綁成同一個問題", "FORMULATION", 3)
        text(ax, 0.08, 0.67, "選哪些桶", 29, bold=True)
        text(ax, 0.08, 0.57, "裝載量不能超過車廂容量", 22)
        text(ax, 0.08, 0.49, "每桶只能完整收取一次", 20, color=GRAY)
        text(ax, 0.53, 0.67, "依什麼順序", 29, bold=True)
        text(ax, 0.53, 0.57, "順序決定行駛成本", 22)
        text(ax, 0.53, 0.49, "從起點出發，在集中地結束", 20, color=GRAY)
        rule(ax, 0.08, 0.38, 0.91, 0.38, BLUE, 2)
        text(ax, 0.08, 0.32, "路線 = 起點 → 選中的桶 → 集中地", 27, bold=True)
        text(ax, 0.08, 0.23, "背包選取與路徑排序必須一起求解", 20, color=GRAY)
        save(pdf, fig)

        # 04 — objective derivation
        fig, ax = slide("把三個目標化為可比較的分數", "OBJECTIVE", 4)
        for x, number, title, note in (
            (0.08, "①", "時間", "總時間 / 參考時間"),
            (0.38, "②", "能耗", "總能耗 / 參考能耗"),
            (0.68, "③", "未裝載比例", "1 - 裝載量 / 容量"),
        ):
            text(ax, x, 0.69, number, 34, color=BLUE, bold=True)
            text(ax, x, 0.58, title, 28, bold=True)
            text(ax, x, 0.48, note, 20, color=GRAY)
        rule(ax, 0.08, 0.37, 0.90, 0.37)
        text(ax, 0.08, 0.31, "總分 = wT × 時間比 + wE × 能耗比 + wL × 空位比", 24, bold=True)
        text(ax, 0.08, 0.22, "本次基準權重：時間 25%  /  能耗 15%  /  裝載 60%", 21, color=BLUE)
        save(pdf, fig)

        # 05 — why hard
        fig, ax = slide("為什麼不能直接算出最優路線？", "COMPLEXITY", 5)
        text(ax, 0.08, 0.68, "把行駛成本設為零", 26, bold=True)
        text(ax, 0.08, 0.59, "只剩「哪些桶能剛好裝滿」", 22)
        text(ax, 0.08, 0.51, "→ Subset Sum", 25, color=BLUE, bold=True)
        rule(ax, 0.51, 0.46, 0.51, 0.74)
        text(ax, 0.57, 0.68, "要求全部站點都訪問", 26, bold=True)
        text(ax, 0.57, 0.59, "只剩「拜訪順序」", 22)
        text(ax, 0.57, 0.51, "→ Hamiltonian Path", 24, color=BLUE, bold=True)
        rule(ax, 0.08, 0.38, 0.91, 0.38, GRID)
        text(ax, 0.08, 0.31, "兩個特例都難；即使距離滿足三角不等式，問題仍 NP-hard", 21, bold=True)
        text(ax, 0.08, 0.22, "所以在時間限制內尋找高品質可行解", 21, color=GRAY)
        save(pdf, fig)

        # 06 — algorithm
        fig, ax = slide("提案演算法：先建路，再改良", "ALGORITHM", 6)
        stages = [
            (0.08, "01", "多個起點", "從不同第一個垃圾桶開始"),
            (0.39, "02", "後悔值插入", "比較最佳與次佳位置"),
            (0.70, "03", "局部改良", "插入、替換與 2-opt"),
        ]
        for x, number, heading, detail in stages:
            rule(ax, x, 0.69, x + 0.23, 0.69, BLUE, 3)
            text(ax, x, 0.65, number, 40, color=BLUE, bold=True)
            text(ax, x, 0.52, heading, 27, bold=True)
            text(ax, x, 0.43, detail, 19, color=GRAY)
        rule(ax, 0.08, 0.32, 0.91, 0.32)
        text(ax, 0.08, 0.26, "同時優化：收哪一桶  +  插在路線的哪裡", 23, bold=True)
        text(ax, 0.08, 0.18, "與 Greedy、隨機、Beam、局部搜尋和窮舉比較", 19, color=GRAY)
        save(pdf, fig)

        # 07 — test protocol
        fig, ax = slide("同一規則測 10、50、100 站點", "TESTBED", 7)
        for x, number in ((0.09, "10"), (0.41, "50"), (0.73, "100")):
            text(ax, x, 0.68, number, 62, color=BLUE, bold=True)
            text(ax, x, 0.54, "站點", 22)
        rule(ax, 0.08, 0.43, 0.91, 0.43)
        text(ax, 0.08, 0.37, "每種規模 3 個固定種子", 23, bold=True)
        text(ax, 0.54, 0.37, "每次最多 3 秒", 23, bold=True)
        text(ax, 0.08, 0.25, "隨機垃圾量、容量不足以全收；邊成本符合三角不等式", 19, color=GRAY)
        text(ax, 0.08, 0.18, "超時或無效路線記失敗，沒有中間解分數", 19, color=GRAY)
        save(pdf, fig)

        # 08 — actual baseline chart with direct labels
        fig, ax = slide("站點越多，提案優勢越明顯", "BASELINE DATA", 8)
        text(ax, 0.58, 0.76, "■ 提案", 18, color=BLUE, bold=True)
        text(ax, 0.73, 0.76, "■ 最佳 baseline", 18, color=GRAY, bold=True)
        for row, v in enumerate((10, 50, 100)):
            y = 0.65 - row * 0.18
            proposed = average(baseline, "objective", V=v, algorithm="our_propose")
            other = min(average(baseline, "objective", V=v, algorithm=name)
                        for name in ("greedy", "random_search", "beam_search", "local_search"))
            text(ax, 0.08, y + 0.015, f"V={v}", 23, bold=True)
            rect(ax, 0.29, y + 0.01, proposed / 0.16 * 0.42, 0.045, BLUE)
            rect(ax, 0.29, y - 0.055, other / 0.16 * 0.42, 0.045, "#9CA3AF")
            text(ax, 0.78, y + 0.02, f"{proposed:.3f}", 20, color=BLUE, bold=True)
            text(ax, 0.78, y - 0.047, f"{other:.3f}", 20, color=GRAY)
        text(ax, 0.08, 0.18, "平均目標值，越低越好；V=10 的窮舉最優為 0.105", 19, color=GRAY)
        save(pdf, fig)

        # 09 — actual weight sensitivity scatter
        fig, ax = slide("不同權重，改變時間與裝載取捨", "WEIGHT DATA", 9)
        chart_x0, chart_x1 = 0.16, 0.81
        chart_y0, chart_y1 = 0.28, 0.72
        rule(ax, chart_x0, chart_y0, chart_x1, chart_y0, DARK, 1.5)
        rule(ax, chart_x0, chart_y0, chart_x0, chart_y1, DARK, 1.5)
        for rate in (40, 60, 80, 100):
            y = chart_y0 + (rate - 30) / 75 * (chart_y1 - chart_y0)
            rule(ax, chart_x0, y, chart_x1, y, GRID, 0.8)
            text(ax, 0.08, y + 0.017, f"{rate}%", 16, color=GRAY)
        for seconds in (200, 300, 400, 500):
            x = chart_x0 + (seconds - 180) / 360 * (chart_x1 - chart_x0)
            rule(ax, x, chart_y0, x, chart_y1, GRID, 0.8)
            text(ax, x, 0.245, str(seconds), 16, color=GRAY, ha="center")
        marks = [
            ("平衡／裝載", "balanced", BLUE, (-0.09, 0.07)),
            ("時間／能耗", "time_first", DARK, (0.015, -0.055)),
            ("成本優先", "cost_first", DARK, (0.015, 0.055)),
        ]
        for label, scenario, color, (dx, dy) in marks:
            seconds = average(pooled, "time_s", V=100, scenario=scenario)
            fill = average(pooled, "fill_ratio", V=100, scenario=scenario) * 100
            energy = average(pooled, "energy_Wh", V=100, scenario=scenario)
            x = chart_x0 + (seconds - 180) / 360 * (chart_x1 - chart_x0)
            y = chart_y0 + (fill - 30) / 75 * (chart_y1 - chart_y0)
            ax.scatter([x], [y], s=230, color=color, transform=ax.transAxes, zorder=4)
            text(ax, x + dx, y + dy, f"{label}  {fill:.0f}%  /  {energy:.1f} Wh",
                 18, color=color, bold=True)
        text(ax, 0.16, 0.18, "橫軸：平均行駛時間（秒）→ 越左越快", 18, color=GRAY)
        text(ax, 0.65, 0.18, "縱軸：裝載率 ↑", 18, color=GRAY)
        save(pdf, fig)

        # 10 — conclusion
        fig, ax = slide("結論：先能準時算出，再接真實成本", "CONCLUSION", 10)
        points = [
            ("01", "小規模可用窮舉驗證", "10 站點有最優值；50、100 站點窮舉超時"),
            ("02", "提案在這批資料較好", "100 站點平均分數 0.110，仍不保證最優"),
            ("03", "權重反映任務偏好", "裝載、時間、能耗必須一起報告"),
        ]
        for index, (number, heading, detail) in enumerate(points):
            y = 0.69 - index * 0.18
            text(ax, 0.08, y, number, 32, color=BLUE, bold=True)
            text(ax, 0.23, y, heading, 27, bold=True)
            text(ax, 0.23, y - 0.07, detail, 19, color=GRAY)
        text(ax, 0.08, 0.16, "下一步：增加獨立實例，量測真實路線的時間與能耗", 18, color=GRAY)
        save(pdf, fig)
    print(OUTPUT)


if __name__ == "__main__":
    main()
