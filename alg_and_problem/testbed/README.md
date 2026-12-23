# 單趟清運路徑演算法 testbed

本目錄實作 [問題定義](../problem_formulation.md) 的單車、單趟、選桶加排序模型。它測試演算法在固定 wall-clock 期限內能否交出**合法路線**，並比較時間、能耗、裝載量和加權目標值。這是站點層的合成資料；目前不模擬 LiDAR、障礙物、樓層或 MQTT。

## 執行

從專案根目錄執行，僅需 Python 3.10 以上標準函式庫：

~~~bash
python -m unittest discover -s alg_and_problem/testbed/tests -t . -v
python -m alg_and_problem.testbed.runner
~~~

權重敏感度與圖表另外使用 Matplotlib；先執行預設 benchmark，再執行：

~~~bash
python -m alg_and_problem.testbed.weight_study
python -m alg_and_problem.testbed.make_analysis
python -m alg_and_problem.create_briefing
~~~

完整解讀見 [數據分析](../data_analysis.md)，投影片是 [PDF 簡報](../route_optimization_briefing.pdf)。

預設評測 $V\in\{10,50,100\}$、種子 11／23／47、每個「演算法 × 實例」**3 秒**。結果存到 [results/baseline.csv](results/baseline.csv)。也可以指定一個較小的試跑：

~~~bash
python -m alg_and_problem.testbed.runner --sizes 10 --seeds 11 --timeout 3 --output alg_and_problem/testbed/results/smoke.csv
~~~

要輸出同一組確定性實例的 JSON，可執行：

~~~bash
python -m alg_and_problem.testbed.generator
~~~

生成的 JSON 放在 instances/。執行 runner 時會在暫存目錄生成相同內容，不依賴先前輸出的 JSON。$V$ 是**總站點數**，含起點 0、終點 $V-1$，實際垃圾桶數是 $V-2$。

## 實例生成規則與假設

| 參數 | 本版設定 |
| --- | --- |
| 平面與位置 | 100 m × 100 m 空曠平面；起點 $(5,50)$、終點 $(95,50)$，垃圾桶座標由固定種子均勻抽樣。 |
| 連通性 | 每對不同站點都有一條直線路徑，形成對稱完全圖。這是**無障礙合成場景**，並非真實建築的穿牆路徑。 |
| 垃圾量 | 每桶獨立抽取整數 $q_i\in[1,9]$，「標準袋當量」；每桶完整收取，不能分批。 |
| 容量 | $Q=\max(\max_i q_i,\lfloor0.35\sum_iq_i\rfloor)$，且生成器保證 $\sum_iq_i>Q$。最低收取量 $L_{\min}=1$。 |
| 時間成本 | 兩點歐氏距離 $D_{ij}$，速度假設 0.5 m/s，$t_{ij}=D_{ij}/0.5$ 秒。 |
| 能耗成本 | 同一條直線路徑的 $e_{ij}=0.035D_{ij}+0.012(|\Delta x|+|\Delta y|)$ Wh。方向項代表額外行駛能耗，是合成係數，尚未以實車校正。 |
| 三角不等式 | 歐氏距離、Manhattan 距離及其非負線性組合都滿足三角不等式；因此時間與能耗矩陣**分別**是 metric。程式也逐三點驗證。 |
| 服務成本 | 每桶收取 2 秒、0.1 Wh；終點卸貨 3 秒、0.2 Wh。 |
| 正規化 | $T_{\rm ref},E_{\rm ref}$ 取固定的「拜訪所有垃圾桶之 nearest-neighbor 路線」成本。這條路線通常超載，**只作為尺度**，不作可行解或演算法成績。 |
| 權重 | $w_T=0.25,\ w_E=0.15,\ w_L=0.60$；越小的目標值越好。 |
| 其他限制 | 不設額外任務期限 $H$ 或電池能量上限 $E_{\rm use}$；這兩項須等硬體測量後再加。 |

所有演算法在同一實例上使用**相同**資料、權重和限制。座標、垃圾量、矩陣和參考尺度由種子完整決定。時間與能耗的數值只能視為比較用的合成成本，不能當實車續航預測。

## 成功、失敗與計分

合法答案須為 [0, bin1, ..., V-1]，至少收一桶，每桶最多一次，且 $1\le L\le Q$。worker 在獨立 Python 程序中執行演算法，再用共同的 route_metrics 驗證；它計算

$$
J=0.25\,T/T_{\rm ref}+0.15\,E/E_{\rm ref}+0.60(1-L/Q).
$$

runner 對每次程序施加**硬性的 3 秒 wall-clock timeout**，包含 Python 啟動、載入 JSON、求解、驗證與輸出。超時、程序錯誤、無效路線都標為 failed；超時時即使演算法內部曾有暫存答案，也**不接受**。runtime_s 是含程序啟動的實測時間；不同電腦的時間不可直接比較。CSV 的 objective、fill_ratio、route_time_s、route_energy_Wh 只對成功結果有意義。

## 演算法

| 資料夾 | 方法 | 定位 |
| --- | --- | --- |
| [greedy](greedy/) | 每次從目前末端接上使目標變化最好的桶；再加入無益時停止。 | 快速但順序與局部決策受限。 |
| [exp_bruteforce](exp_bruteforce/) | 列舉所有容量可行的非空有序子集合。 | 小規模精確最優值；大規模預期超時。 |
| [random_search](random_search/) | 固定種子抽樣 300 個亂數排序，保留最佳可行前綴。 | 隨機搜尋基線。 |
| [beam_search](beam_search/) | 每層保留 16 個不同桶集合的較佳部分路線，逐步追加。 | 固定寬度搜尋。 |
| [local_search](local_search/) | 從 greedy 解出發，做插入、刪除、替換及 2-opt，直到局部無改善或 6 輪。 | 區域改良基線。 |
| [our_propose](our_propose/) | 多個起始桶、考慮位置後悔值的容量可行插入，再做區域改良。 | 初版提案；尚無最優性或近似比保證。 |

各演算法只回傳路線；分數、合法性和超時由共用程式決定，避免每個方法自行計分。exp_bruteforce 的成功結果才可作為同一實例的最佳值；其他成功結果只能算可行解。V=50／100 的最優值未知，不可把最佳 baseline 誤稱全域最優。

## 目錄與後續改進

- generator.py：可重現的 metric 實例生成。
- model.py：共同目標、合法性與三角不等式驗證。
- worker.py、runner.py：隔離執行、硬超時及 CSV 匯出。
- tests/：生成規則、精確解、答案驗證與超時測試。
- results/：目前電腦的評測資料與觀察。
- weight_study.py：換權重重新求解並保存路線與績效。
- make_analysis.py：交叉評分候選路線，產出圖表與權重比較 CSV。

若未來改為真實建築，需要從同一條底層可行路徑估計每條邊的時間與能耗；若兩種指標各自用不同最短路計算，所得成本組合可能沒有實際路徑可執行。車輛載重對能耗的影響、電梯等待、電池限制與多次卸貨，都需先更新問題模型、生成規則及評分器，再比較演算法。
