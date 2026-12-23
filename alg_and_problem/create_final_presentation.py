"""Build the eight-minute SmartWaste final presentation as a 16:9 PDF.

The layout matches route_optimization_briefing.pdf: white canvas,
electric blue accents, and Microsoft JhengHei typography.
"""

from __future__ import annotations

import csv
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyArrowPatch, Rectangle


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "smartwaste_final_presentation.pdf"
PRODUCT = ROOT / "assets" / "townew_t1s.webp"
RESULTS = ROOT / "testbed" / "results"
REGULAR = Path("C:/Windows/Fonts/msjh.ttc")
BOLD = Path("C:/Windows/Fonts/msjhbd.ttc")
BLUE, DARK, GRAY = "#2F6BFF", "#2B2B2B", "#626B78"
GRID, PALE, GREEN, ORANGE = "#E6EAF2", "#F7F9FC", "#15806A", "#C77718"
N = 15


def txt(ax, x, y, s, size=22, *, color=DARK, bold=False, ha="left", va="top"):
    ax.text(x, y, s, fontsize=size, color=color,
            fontproperties=FontProperties(fname=str(BOLD if bold else REGULAR)),
            ha=ha, va=va, transform=ax.transAxes, zorder=5)


def line(ax, x1, y1, x2, y2, *, color=GRID, lw=1, ls="-"):
    ax.plot([x1, x2], [y1, y2], color=color, lw=lw, ls=ls,
            transform=ax.transAxes, clip_on=False, zorder=2)


def box(ax, x, y, w, h, *, fill=PALE, edge=None, lw=1):
    ax.add_patch(Rectangle((x, y), w, h, transform=ax.transAxes,
                           facecolor=fill, edgecolor=edge or fill, lw=lw, zorder=1))


def arrow(ax, x1, y1, x2, y2, *, color=BLUE, lw=2.2, dashed=False):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2),
                 arrowstyle="-|>", mutation_scale=17, lw=lw,
                 linestyle="--" if dashed else "-", color=color,
                 transform=ax.transAxes, zorder=4))


def slide(section, number, title=None):
    fig, ax = plt.subplots(figsize=(16, 9))
    fig.patch.set_facecolor("white")
    ax.set_position([0, 0, 1, 1])
    ax.set(xlim=(0, 1), ylim=(0, 1), xticks=[], yticks=[])
    for spine in ax.spines.values():
        spine.set_visible(False)
    txt(ax, 0.06, 0.965, f"SMART WASTE  /  {section}", 13, color=BLUE, bold=True)
    txt(ax, 0.94, 0.965, f"{number:02d} / {N:02d}", 13, color=GRAY, ha="right")
    if title:
        txt(ax, 0.06, 0.855, title, 35, bold=True)
    return fig, ax


def save(pdf, fig):
    pdf.savefig(fig)
    plt.close(fig)


def rows(name):
    with (RESULTS / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def avg(data, field, **filters):
    return mean(float(r[field]) for r in data if r[field]
                and all(r[k] == str(v) for k, v in filters.items()))


def main():
    if not (REGULAR.exists() and BOLD.exists() and PRODUCT.exists()):
        raise FileNotFoundError("Presentation font or product photo is missing")
    plt.rcParams["pdf.fonttype"] = 42
    baseline = rows("baseline.csv")
    weights = rows("weight_pool_best.csv")

    with PdfPages(OUTPUT, metadata={"Title": "SmartWaste｜物聯網自動清運系統",
                                    "Author": "IoTfinalProject"}) as pdf:
        # 01 Cover
        fig, ax = slide("FINAL PRESENTATION", 1)
        txt(ax, .06, .74, "SmartWaste", 60, bold=True)
        txt(ax, .06, .61, "從感測滿桶，到自動清運", 39)
        line(ax, .06, .50, .68, .50, color=BLUE, lw=3)
        txt(ax, .06, .42, "IoT 導論 Term Project  ·  2026.12.24", 23, color=GRAY)
        save(pdf, fig)

        # 02 Need + competition, with genuine product image.
        fig, ax = slide("NEED + COMPETITION", 2, "Motivation")
        txt(ax, .06, .78, "垃圾桶會打包，垃圾袋仍要人搬", 25, color=BLUE)
        box(ax, .06, .28, .36, .43)
        im = plt.imread(PRODUCT)
        image_ax = fig.add_axes([.105, .305, .255, .38], zorder=3)
        image_ax.imshow(im)
        image_ax.axis("off")
        txt(ax, .46, .70, "消費型智慧桶", 26, bold=True)
        txt(ax, .46, .61, "可自動封袋、換袋", 23)
        txt(ax, .46, .52, "封好的袋子仍須人工取出與運送", 23, color=BLUE, bold=True)
        line(ax, .46, .43, .91, .43, color=BLUE, lw=2)
        txt(ax, .46, .37, "大型辦公室：桶多、距離遠、每天反覆搬運", 21)
        txt(ax, .46, .30, "目標：讓感測、派車、運送與集中形成閉環", 21)
        txt(ax, .06, .18, "產品照片與功能：TOWNEW T1S 官方網站", 14, color=GRAY)
        save(pdf, fig)

        # 03 Benefit: before/after, with honest current-state labeling.
        fig, ax = slide("APPROACH + BENEFIT", 3, "把「巡桶搬運」改成「滿桶派車」")
        txt(ax, .08, .68, "現在的人工流程", 27, bold=True)
        txt(ax, .08, .57, "巡查 → 發現滿桶 → 搬到集中站", 23)
        txt(ax, .08, .45, "桶數越多，固定巡查與往返越頻繁", 20, color=GRAY)
        line(ax, .49, .39, .49, .73)
        txt(ax, .54, .68, "SmartWaste 目標流程", 27, bold=True)
        txt(ax, .54, .57, "感測 → 雲端排程 → 車到桶 → 卸載", 23, color=BLUE, bold=True)
        txt(ax, .54, .45, "只在需要時派車；人力轉為監督與維護", 20, color=GRAY)
        line(ax, .08, .33, .91, .33, color=BLUE, lw=2)
        txt(ax, .08, .26, "量化指標：每月人工移運分鐘、任務完成率、清運時間與能耗", 21)
        save(pdf, fig)

        # 04 Two distinct devices, each with its own RPi and northbound link.
        fig, ax = slide("CONNECTED THINGS + CONVERSION", 4, "現場設備如何交換資料？")
        txt(ax, .50, .79, "NORTHBOUND  ·  Wi-Fi / MQTT over TLS  →  AWS", 20,
            color=BLUE, bold=True, ha="center")
        box(ax, .07, .21, .39, .48, fill="white", edge=GRID, lw=2)
        box(ax, .54, .21, .39, .48, fill="white", edge=GRID, lw=2)
        txt(ax, .09, .67, "垃圾桶", 25, bold=True)
        txt(ax, .56, .67, "垃圾車", 25, bold=True)
        box(ax, .16, .52, .21, .09, fill="#EAF0FF")
        txt(ax, .265, .595, "Raspberry Pi", 20, bold=True, ha="center")
        box(ax, .16, .40, .21, .09)
        txt(ax, .265, .475, "Arduino", 20, bold=True, ha="center")
        box(ax, .09, .26, .15, .09)
        txt(ax, .165, .335, "超聲波感測器", 17, ha="center")
        box(ax, .28, .26, .15, .09)
        txt(ax, .355, .335, "底板伺服馬達", 17, ha="center")
        arrow(ax, .265, .49, .265, .52, lw=1.7)
        txt(ax, .36, .51, "USB Serial", 14, color=BLUE)
        arrow(ax, .165, .35, .22, .40, lw=1.6)
        arrow(ax, .31, .40, .355, .35, lw=1.6)
        box(ax, .63, .52, .21, .09, fill="#EAF0FF")
        txt(ax, .735, .595, "Raspberry Pi", 20, bold=True, ha="center")
        box(ax, .56, .40, .16, .09)
        txt(ax, .64, .475, "Camera V2", 17, ha="center")
        box(ax, .76, .40, .15, .09)
        txt(ax, .835, .475, "PCA9685", 17, ha="center")
        box(ax, .64, .26, .27, .09)
        txt(ax, .775, .335, "舵機 + 直流馬達", 17, ha="center")
        arrow(ax, .64, .49, .69, .52, lw=1.6)
        arrow(ax, .78, .52, .835, .49, lw=1.6)
        arrow(ax, .835, .40, .835, .35, lw=1.6)
        txt(ax, .575, .515, "CSI", 14, color=BLUE)
        txt(ax, .84, .515, "I²C", 14, color=BLUE)
        arrow(ax, .265, .61, .47, .73)
        arrow(ax, .735, .61, .53, .73)
        txt(ax, .08, .15, "南向：USB Serial / CSI / I²C；感測器與馬達由各自端點控制", 19, color=BLUE)
        save(pdf, fig)

        # 05 Cloud and app, show actual deployment status.
        fig, ax = slide("CYBER + COGNITION", 5, "雲端協調、App 監看，並保留人為控制")
        for x, title, detail in (
            (.07, "現場 Gateway", "RPi Python\n狀態上報 / 執行命令"),
            (.39, "AWS 後端", "IoT Core + Lambda\nDynamoDB 任務佇列"),
            (.72, "Flutter App", "Cognito 登入\nHTTPS API 看狀態 / 派車"),
        ):
            box(ax, x, .43, .23, .27)
            txt(ax, x + .02, .66, title, 26, bold=True)
            a, b = detail.split("\n")
            txt(ax, x + .02, .56, a, 19)
            txt(ax, x + .02, .49, b, 18)
        arrow(ax, .30, .56, .39, .56)
        arrow(ax, .62, .56, .72, .56)
        txt(ax, .345, .72, "MQTT / TLS", 15, color=BLUE, ha="center")
        txt(ax, .67, .72, "HTTPS", 15, color=BLUE, ha="center")
        txt(ax, .08, .32, "實作：桶與卸載伺服可接收雲端命令；網頁車輛模擬完成流程", 21)
        save(pdf, fig)

        # 06 live demo placeholder, large and sparse.
        fig, ax = slide("LIVE DEMO", 6)
        txt(ax, .06, .72, "現場展示", 62, bold=True)
        txt(ax, .06, .57, "從桶滿度到派車，再到清運完成", 29, color=BLUE)
        line(ax, .06, .48, .91, .48, color=BLUE, lw=3)
        for x, n, label in ((.09, "01", "超聲波滿度"), (.36, "02", "App / 雲端派車"),
                            (.65, "03", "車輛循線、桶底開啟")):
            txt(ax, x, .39, n, 34, color=BLUE, bold=True)
            txt(ax, x, .30, label, 22, bold=True)
        save(pdf, fig)

        # 07 Route scenario, matches briefing story.
        fig, ax = slide("ROUTE PROBLEM", 7, "Problem")
        txt(ax, .06, .78, "一趟車，該先去哪些桶？", 25, color=BLUE)
        nodes = [(.15, .48, "出發"), (.38, .66, "桶 A"), (.50, .39, "桶 B"),
                 (.69, .63, "桶 C"), (.86, .46, "集中站")]
        for i, (x1, y1, _) in enumerate(nodes):
            for x2, y2, _ in nodes[i + 1:]:
                line(ax, x1, y1, x2, y2, lw=1.2)
        for i, (x, y, label) in enumerate(nodes):
            ax.scatter([x], [y], s=650 if i in (0, 4) else 520,
                       color=DARK if i in (0, 4) else BLUE,
                       transform=ax.transAxes, zorder=3)
            txt(ax, x, y - .055, label, 20, ha="center")
        txt(ax, .08, .26, "選桶 + 排順序：車容量有限，邊有時間與能耗", 24, bold=True)
        txt(ax, .08, .18, "complete graph 是規劃抽象；真實場域仍需地圖、避障與路徑執行", 17, color=GRAY)
        save(pdf, fig)

        # 08 Formulation + complexity.
        fig, ax = slide("FORMULATION", 8, "同時兼顧時間、能耗與裝載率")
        for x, heading, detail in ((.08, "時間 T", "行駛 + 收運"),
                                   (.38, "能耗 E", "行駛 + 動作"),
                                   (.68, "裝載率 L / Q", "已收垃圾 / 容量")):
            txt(ax, x, .69, heading, 28, color=BLUE, bold=True)
            txt(ax, x, .58, detail, 20)
        line(ax, .08, .48, .91, .48, color=BLUE, lw=2)
        txt(ax, .08, .42, "min J = wT · T/Tref + wE · E/Eref + wL · (1 - L/Q)", 28, bold=True)
        txt(ax, .08, .32, "條件：L <= Q；任務時間 <= 上限；能耗 <= 可用電量", 21)
        txt(ax, .08, .23, "設 edge cost=0 時，問題 reduce 成 Knapsack → NP-hard", 20, color=GRAY)
        save(pdf, fig)

        # 09 Baselines: what each comparator actually searches.
        fig, ax = slide("BASELINE ALGORITHMS", 9, "我們和哪些方法比較？")
        baseline_notes = (
            ("Exhaustive search", "列舉所有容量可行的有序桶集合，求精確解；大規模會超時"),
            ("Greedy", "每次挑立即 ΔJ 最佳的下一桶，直接接在路線末端"),
            ("Random search", "隨機打亂桶順序 300 次，保留最好的可行前綴"),
            ("Beam search", "每層只保留分數最佳的 16 條部分路線"),
            ("Local search", "從 Greedy 出發，做插入、刪除、替換與 2-opt"),
        )
        for i, (name, detail) in enumerate(baseline_notes):
            y = .69 - i * .12
            txt(ax, .08, y, name, 23, color=BLUE, bold=True)
            txt(ax, .38, y, detail, 18)
            line(ax, .08, y - .085, .91, y - .085)
        save(pdf, fig)

        # 10 Proposed algorithm and exact ranking formula from solver.py.
        fig, ax = slide("PROPOSED ALGORITHM", 10, "我們的解法：先建路線，再修路線")
        for x, number, heading, detail in (
            (.08, "01", "多樣起點", "以不同種子桶建初始路線"),
            (.39, "02", "插入新點", "掃描每個未選桶與插入位置"),
            (.70, "03", "局部搜尋", "增刪、替換與 2-opt"),
        ):
            line(ax, x, .69, x + .23, .69, color=BLUE, lw=3)
            txt(ax, x, .65, number, 42, color=BLUE, bold=True)
            txt(ax, x, .52, heading, 27, bold=True)
            txt(ax, x, .43, detail, 19, color=GRAY)
        line(ax, .08, .32, .91, .32)
        txt(ax, .08, .27, "rank = ΔJ_best - 0.08(ΔJ_second - ΔJ_best)", 24, color=BLUE, bold=True)
        txt(ax, .08, .18, "只接受 J 改善且符合限制的路線；每例限時 3 秒", 19, color=GRAY)
        save(pdf, fig)

        # 10 Benchmark chart, data directly from CSV.
        fig, ax = slide("SIMULATION RESULTS", 11, "50 / 100 點時，3 秒內得到較好的路線")
        txt(ax, .57, .76, "我們的演算法", 17, color=BLUE, bold=True)
        txt(ax, .75, .76, "最佳其他 baseline", 17, color=GRAY, bold=True)
        for i, v in enumerate((10, 50, 100)):
            y = .65 - i * .18
            ours = avg(baseline, "objective", V=v, algorithm="our_propose")
            names = ("exp_bruteforce", "greedy", "random_search", "beam_search", "local_search") if v == 10 else ("greedy", "random_search", "beam_search", "local_search")
            other = min(avg(baseline, "objective", V=v, algorithm=n) for n in names)
            txt(ax, .08, y + .01, f"V={v}", 22, bold=True)
            box(ax, .29, y + .01, ours / .16 * .43, .045, fill=BLUE)
            box(ax, .29, y - .055, other / .16 * .43, .045, fill="#A8B0BC")
            txt(ax, .80, y + .02, f"{ours:.3f}", 20, color=BLUE, bold=True)
            txt(ax, .80, y - .047, f"{other:.3f}", 20, color=GRAY)
        txt(ax, .08, .17, "J 越小越好；V=10 的精確解 0.105 略優於我們 0.106", 18, color=GRAY)
        save(pdf, fig)

        # 11 Weight sensitivity / tradeoff, 3-seed means.
        fig, ax = slide("TRADEOFF", 12, "權重決定車會「多收」還是「快回」")
        def m(scenario, field):
            return avg(weights, field, V=100, scenario=scenario)
        for i, (scenario, label, color) in enumerate((
            ("balanced", "平衡權重", BLUE),
            ("time_first", "時間優先", DARK),
            ("cost_first", "成本優先", GRAY),
        )):
            y = .67 - i * .17
            txt(ax, .08, y, label, 25, color=color, bold=True)
            txt(ax, .42, y, f"裝載 {m(scenario, 'fill_ratio')*100:.0f}%", 23)
            txt(ax, .65, y, f"{m(scenario, 'time_s'):.0f} 秒", 23)
            txt(ax, .83, y, f"{m(scenario, 'energy_Wh'):.1f} Wh", 20)
            line(ax, .08, y - .08, .91, y - .08)
        txt(ax, .08, .17, "V=100、3 個合成案例平均；秒數與 Wh 為模擬值，尚非實車量測", 17, color=GRAY)
        save(pdf, fig)

        # 13 Incremental deployment scenario requested by the team.
        fig, ax = slide("RESOURCE + VALUATION", 13, "人力移運成本與增量硬體預算")
        txt(ax, .08, .70, "12 桶辦公區 · 情境估算", 27, bold=True)
        txt(ax, .08, .60, "每桶每天 2 次 × 每次人工搬運 3 分鐘", 22)
        txt(ax, .08, .52, "= 72 分鐘 / 日 = 26.4 小時 / 月（22 天）", 22)
        txt(ax, .08, .42, r"以 NT\$500 / 小時計：NT\$13,200 / 月", 23, color=BLUE, bold=True)
        line(ax, .54, .35, .54, .74)
        txt(ax, .59, .70, "增量硬體預算", 26, bold=True)
        txt(ax, .59, .60, r"每桶：Wi-Fi MCU + 超聲波約 NT\$500", 19)
        txt(ax, .59, .52, r"車端：約 NT\$3,000", 21)
        txt(ax, .59, .42, r"12 × 500 + 3,000 = NT\$9,000", 23, color=BLUE, bold=True)
        line(ax, .08, .32, .91, .32, color=BLUE, lw=2)
        txt(ax, .08, .25, "桶端只計新增感測與 Wi-Fi 控制；車端以改裝預算計", 19, color=GRAY)
        save(pdf, fig)

        # 14 Future outlook.
        fig, ax = slide("FUTURE OUTLOOK", 14, "未來展望")
        for x, n, head, detail in (
            (.08, "01", "LiDAR 導航", "借鏡掃地機器人\n建圖、定位與避障\n擺脫固定黑線"),
            (.39, "02", "n 桶 m 車", "從單車單趟擴展\n多車派遣與路徑規劃\n納入容量和電量"),
            (.70, "03", "端到端驗證", "雲端指令接實體車\n桶車對位與卸載\n量測工時和能耗"),
        ):
            txt(ax, x, .69, n, 39, color=BLUE, bold=True)
            txt(ax, x, .59, head, 27, bold=True)
            for j, item in enumerate(detail.split("\n")):
                txt(ax, x, .48 - .085 * j, item, 19)
        line(ax, .08, .21, .91, .21, color=BLUE, lw=2)
        txt(ax, .08, .18, "目標：從單車循線原型，走向多車的室內自主清運", 20)
        save(pdf, fig)

        # 15 Only genuine external sources; no project or course references.
        fig, ax = slide("REFERENCES", 15, "資料來源")
        txt(ax, .08, .71, "自動封袋垃圾桶 · TOWNEW T1S", 26, bold=True)
        txt(ax, .08, .63, "https://townew.com/products/t1s/", 20, color=BLUE)
        txt(ax, .08, .53, "產品照片：TOWNEW 官方", 20, color=GRAY)
        line(ax, .08, .45, .91, .45)
        txt(ax, .08, .38, "辦公室清潔報價 · 叫我潔潔", 26, bold=True)
        txt(ax, .08, .30, r"單次 4 小時 NT\$2,000，即 NT\$500 / 小時", 21)
        txt(ax, .08, .22, "https://callmesis.com.tw/services/office-cleaning", 20, color=BLUE)
        save(pdf, fig)

    print(OUTPUT)


if __name__ == "__main__":
    main()
