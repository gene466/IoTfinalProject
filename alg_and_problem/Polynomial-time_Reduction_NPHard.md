# 垃圾車單趟清運問題的多項式時間歸約與 NP-hardness

## 1. 要證明的問題

沿用 [problem_formulation.md](problem_formulation.md) 的單車、單趟、完整收取模型。給定出發點 $s$、卸貨點 $d$、垃圾桶集合 $B$、容量 $Q$、各桶垃圾量 $q_i$、每條有向邊的時間 $t_{ij}$ 與能耗 $e_{ij}$、服務成本，以及固定的正規化尺度與非負權重。路線為

$$
\pi=(s,i_1,\ldots,i_k,d),\quad k\ge1,\quad
L(\pi)=\sum_{r=1}^{k}q_{i_r}\le Q,
$$

其中每桶至多出現一次。要最小化

$$
J(\pi)=w_T\frac{T(\pi)}{T_{\mathrm{ref}}}
      +w_E\frac{E(\pi)}{E_{\mathrm{ref}}}
      +w_L\left(1-\frac{L(\pi)}{Q}\right).
$$

為了談 NP-completeness，先定義**決策版**：額外給定有理數門檻 $K$，問是否存在可行路線使 $J(\pi)\le K$。若有最低收取量 $L_{\min}$，也須滿足 $L(\pi)\ge L_{\min}$。此處輸入數值採二進位編碼的非負整數或有理數。給定路線後，可在多項式時間內檢查站點、裝載與成本，所以決策版屬於 NP。下列兩個歸約分別說明裝載選擇與 metric 路徑排序的困難性。

## 2. 零邊成本：從 Subset Sum 歸約

[Subset Sum](https://www.cs.cornell.edu/courses/cs4820/2018fa/lectures/subset_sum.pdf) 的決策輸入是正整數 $a_1,\ldots,a_n$ 與目標 $W>0$，問有沒有子集合的總和恰好是 $W$。由這個輸入建造清運實例：

1. 建立 $n$ 個垃圾桶，令 $q_i=a_i$、$Q=W$；另建 $s,d$，並連成完整有向圖。
2. 所有邊的 $t_{ij}=e_{ij}=0$，所有收取與卸貨服務成本也設為 0。
3. 取 $w_L=1$、$w_T=w_E=0$、$T_{\mathrm{ref}}=E_{\mathrm{ref}}=1$，令決策門檻 $K=0$。不必設 $L_{\min}$。

任意非空可行路線都對應一個滿足 $L(\pi)\le W$ 的子集合，且其順序不影響 $J(\pi)=1-L(\pi)/W$。因 $J(\pi)\ge0$，

$$
J(\pi)\le0
\quad\Longleftrightarrow\quad
L(\pi)=W
\quad\Longleftrightarrow\quad
\text{Subset Sum 有解。}
$$

建圖、複製 $a_i$ 及設定常數成本均為多項式時間。因此 Subset Sum $\le_p$ 本問題決策版；最佳化版若能多項式時間求得最優值，也能判斷是否為 0。這個歸約證明**至少弱 NP-hard**。更精確地說，此特例是「物品重量與價值皆為 $q_i$」的背包／Subset Sum，而不是任意重量與價值獨立的 0–1 Knapsack。零邊成本只滿足非嚴格三角不等式，不能據此宣稱正距離的 metric 實例也困難。

## 3. 1–2 metric 成本：從 Hamiltonian Path 歸約

為了覆蓋 testbed 的三角不等式設定，改從無向圖 **Hamiltonian Path** 歸約。輸入圖 $H=(U,F)$，$|U|=n\ge2$；問題是能否找到恰好造訪 $U$ 每個頂點一次的路徑。這是[標準 NP-complete 問題](https://courses.grainger.illinois.edu/cs374al1/fa2026/lectures/NP-hardness-proofs.html)；1–2 metric 化亦是 [metric TSP 證明](https://wwwalbers.cs.tum.edu/personen/khan/Arindam%20Khan_files/2.%20metric%20TSP.pdf) 的基本構造。

建造清運實例：

1. 每個 $u\in U$ 對應一個垃圾桶，再加一個虛擬桶 $z$。所有桶 $q_i=1$，令 $Q=n$，**不設定額外的 $L_{\min}$**。因此桶量總和 $n+1>Q$，符合「不能全收」的情況。
2. 加入起點 $s$ 和終點 $d$。把原圖的邊 $F$、所有 $\{s,u\}$ 與 $\{u,d\}$（$u\in U$）稱為「允許邊」；$z$ 沒有允許邊。對完全圖中不同兩點設定

   $$
   c_{ij}=
   \begin{cases}
   1,&\{i,j\}\text{ 是允許邊},\\
   2,&\text{其他情況},
   \end{cases}
   \qquad
   t_{ij}=e_{ij}=c_{ij}.
   $$

   兩方向成本相同；同點成本可定為 0，但路線不使用自環。由於任兩個不同頂點的成本在 $\{1,2\}$，對任意三個相異頂點有 $c_{ik}\le2\le c_{ij}+c_{jk}$，故時間與能耗**都滿足三角不等式**，而且兩者對應同一條邊。
3. 所有服務成本設 0，令 $R=4n(n+1)$、$T_{\mathrm{ref}}=E_{\mathrm{ref}}=R$，取 $w_T=w_E=1/4$、$w_L=1/2$，決策門檻 $K=(n+1)/(2R)=1/(8n)$。三個目標的權重**都嚴格為正**。

若一條可行路線只收 $L\le n-1$ 桶，單是未使用容量項就至少為 $(1/2)(1/n)=1/(2n)>K$，不可能是 yes 實例。因此任何 $J(\pi)\le K$ 的路線必定收滿 $n$ 桶，經過 $n+1$ 條邊。此時裝載項為 0，且因 $t_{ij}=e_{ij}$，

$$
J(\pi)=\frac{T(\pi)}{2R}\le\frac{n+1}{2R}
\quad\Longleftrightarrow\quad T(\pi)\le n+1.
$$

每條邊成本至少 1，所以這當且僅當所有 $n+1$ 條邊的成本都為 1。虛擬桶 $z$ 不可能被選，故路線恰好造訪所有 $U$；去掉 $s,d$ 後得到 $H$ 的 Hamiltonian Path。反過來，若 $H$ 有路徑 $(u_1,\ldots,u_n)$，則 $(s,u_1,\ldots,u_n,d)$ 每條邊成本為 1、裝滿 $n$ 桶，是 $J=K$ 的可行清運路線。

構造有 $n+3$ 個站點、$O(n^2)$ 條邊，所有邊成本只有 1 或 2，容量與正規化尺度大小為 $O(n^2)$，可在多項式時間完成。因此，即使是**對稱、正成本、完整圖、時間與能耗均滿足三角不等式、$\sum_iq_i>Q$、三個權重皆為正、且沒有額外最低收取量門檻**的特例，決策版仍 NP-complete，最佳化版仍 NP-hard。因數值大小有多項式界，此歸約也給出**強 NP-hardness**。

## 4. 結論與邊界

兩個歸約建立的是**精確求解的最壞情況複雜度**，不表示每個實例都難，也不表示多項式時間演算法無法在期限內找到高品質可行解。對固定小規模可用窮舉核對最優值；較大規模則應比較有限時間內的可行解品質、執行時間與超時率。除非 $\mathrm P=\mathrm{NP}$，不能期待對所有輸入都在多項式時間內精確求出最優解。

本證明不主張任意權重、任意 $L_{\min}$ 的每個固定子類別都強 NP-hard；它證明的是本模型包含上述 NP-hard 特例。若未來加入多車、時間窗或動態路徑，須另行分析，不能直接把這份證明當成新模型的完整複雜度分類。
