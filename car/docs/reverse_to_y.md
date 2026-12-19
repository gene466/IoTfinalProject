# 倒車直到前鏡頭看見 Y 字路口

倒車先回放去程軌跡，回放結束後直接切換到黑線循跡（`track`），此階段油門固定為 -0.15。回程任何階段只要辨識出 Y 字分叉（`y_junction`），就立刻停車並顯示 `arrived`。不要求主幹已入鏡或車身已對正。鏡頭在車頭，看到分叉不代表車輪已到交會點。預設停在這裡。

## 第一次測試

在 Raspberry Pi 的 `car/` 目錄和原本虛擬環境下執行。先把驅動輪架空，確認負油門確實往後，並確認舵機正角向右。倒車前確認車後沒有障礙，安排人在旁可切斷馬達電源。Ctrl+C 可結束，關閉瀏覽器不會停車。

```bash
python main.py drive-check --throttle -0.15 --steering 0 --duration 0.5
```

## 同一次試跑往返

```bash
python main.py follow-line --branch right --kp 30 --throttle 0.15 --duration 10 --return-to-y --panel --drive
```

- 左支線使用 `--branch left`。拔掉 `--drive` 參數可手動移動相機測試，不會啟動馬達。面板連線方式見 [README](../README.md)。每段各自受 `--duration` 限制，最多 10 秒。
- 加上 `--return-to-y` 才會在已進入支線、近端線仍居中且變短時提早停止去程，盡量保留一段可見黑線。此時可能顯示 `short_line`。程式也接受 `duration_complete` 或 `no_candidate` 作為去程暫停原因，這些原因都不代表必然到站。
- 實車會先停車等待。確認車子確實到達預期起倒位置、後方路徑淨空且未搬動，再於終端按 Enter。若中途偏離、失線或車子已被搬動，請按 Ctrl+C 取消。注意：前鏡頭在膠帶終點只看到地板時，按 Enter 仍會啟動倒車。
- 面板顯示行駛階段與負油門。往返合併為同一個 `run.avi`，停車等待不會持續錄影。`frames.jsonl` 中倒車幀有 `reverse=true`。使用 `--debug-dir` 時，回程的個別影格保存在其 `reverse/` 子目錄。

## 只跑倒車

車子仍在原本的去程終點且朝向未變時，可指定該次面板資料夾或其中的 `frames.jsonl`。將下方路徑換成實際目錄，分支要與去程相同。

```bash
python main.py reverse-to-y --branch right --route data/panel/20261219-185307-824742 --duration 10 --panel --drive
```

需有拍到 Y 和進入支線後的前進紀錄。單獨的 AVI 或缺少時間戳的除錯檔無法重建去程。舊面板資料若缺少 branch 欄位，程式無法替你核對左右。

## 倒車停在 Y 之後

`--branch` 指去程走的支線，`--after-y` 指倒回路口之後要做的動作。兩者可獨立指定。以下示範去程走右岔，倒回 Y 再走左岔。先在 `car/` 執行相機測試，手動移動相機模擬行程。實車才加上 `--drive`。

```bash
python main.py follow-line --branch right --return-to-y --after-y left --duration 10 --kp 30 --throttle 0.10 --panel
```

| 參數 | `navigation.after_y` 函式 | 動作 |
| --- | --- | --- |
| `--after-y left` | `enter_left_branch(camera, duration, **options)` | 前進左岔並循線 |
| `--after-y right` | `enter_right_branch(camera, duration, **options)` | 前進右岔並循線 |
| `--after-y home` | `reverse_to_start(camera, path, duration, **options)` | 沿主幹倒車至估計起點，`path` 沿用本趟 `ReturnPath` |

使用舊紀錄時，同樣可在 `reverse-to-y` 加上 `--after-y home` 等參數。只有倒車停止原因為 `returned_to_y` 才接續。實車在 Y 停車後會再等一次 Enter。確認前後淨空、車身未搬動再繼續。三個函式都會重新看當下畫面，第一幀沒有 Y 就以 `junction_lost` 停車。每段各自受 `--duration` 限制。面板紀錄欄位為 `after_y`，除錯影格存於 `--debug-dir` 下的 `after_y/`。

### 前進左岔或右岔

即使車身在黑線外，只要兩條支線在畫面內確實相接，且相接後的黑線至少延伸至畫面高度的 45%，倒車及後續動作就能辨識路口。單一斜線無法確認路口。車會先用交會點相對於校正中心的偏移 `junction_offset` 靠近路口，油門不超過 0.10。即使要進左岔，路口偏右時也可能先往右修正。

近端黑線可見且交會點靠近中心後，接回原有的支線控制。若 Y 字開口已位於畫面下方四分之一，直接瞄準指定支線，避免等到路口消失。出彎後遇到居中且縮短的黑線會以 `short_line` 停車。時限內未完成進彎會回報 `branch_timeout`。

### 沿主幹倒回起點

若只看到 V 字，會依交會點偏移短暫倒車尋找主幹，最多 1.25 秒。主幹入鏡後，使用主幹偏移與方向角控制倒車，油門大小上限 0.15。未能取得主幹、失線或影格過期會停車。前鏡頭看不到車後障礙物。

去程第一次看見 Y 之前的每段時間乘以該段油門，再加總並乘以 1.2 和 `--reverse-time-scale`，除以主幹倒車油門大小，得到預估秒數。倒回時從 Y 退出視野、只剩連續主幹的第一幀開始計時。停止原因 `start_estimated` 代表估計時間已到，車輪打滑、鏡頭位置與速度變化都會影響落點。如果去程一開始就看到 Y，缺少主幹紀錄，會回報 `missing_stem_route` 並保持停車。

三個動作已用合成影格做離線測試，實車的回正幅度與停車位置仍待驗證。

## 終點直退尋線

加上 `--return-to-y` 時，若已在支線上穩定循線、黑線靠近中心且接近直線，畫面中膠帶縮短至 110 列左右（240 列畫面）即先停車，降低滑過終點的機率。若仍滑過頭，倒車第一幀為 `no_candidate` 時依去程末段處理。

- `straight_end=True` 代表去程最後三次指令都不在 Y 字上，舵角在 ±8°、偏移在 ±0.40、航向角在 ±16° 以內。此時使用 `phase=endpoint`，回正舵機、直退尋線，預設時限 1.25 秒。連續兩幀確認近端黑線後，才開始倒序回放。若直接看到路口，立即交由路口辨識處理。
- `straight_end=False` 代表末段沒有足夠的直線證據。使用 `phase=acquire`，按去程軌跡尋線，最多 0.5 秒，不會在看不到線時開始回放岔路。
- `--reverse-acquire-seconds` 可設定 0 至 2 秒。設為 0 可禁止起步時無線倒車。只影響起步，不延長 `--duration` 的總時限。終端的 `motion` 是從第一次倒車命令起算的秒數，`replay` 是已消耗的回放時間。確認後方淨空才按 Enter，若車身已搬動或偏出賽道，請取消並重跑去程。

## 控制與調校

1. 倒序回放去程舵角，保留正負號。前進 0.15 對應倒車 0.18，因此每段回放秒數為去程秒數 × 去程油門 × 1.2 ÷ 倒車油門大小 × 時間倍率。其他油門下的速度比例是估算值。
2. 前鏡頭搜尋全畫面的分叉，單線偵測使用下方 85%。連續兩幀可見近端黑線且目前為單線時進入 `assist`。黑線往畫面外移得越快，越早收回同方向的舵角。預測黑線將貼近邊緣時，逐漸反打至 10°，已經往內修正更多時保留原舵角。總舵角限制在 ±30°。
3. 回放結束後，依黑線近端偏移和方向角調整舵角。循跡不另設時限，整段回程仍受 `--duration` 限制。
4. `--reverse-throttle` 預設 0.20，範圍 0.09 到 0.20。`--reverse-time-scale` 預設 1.0，範圍 0.5 到 2，調整回放時間與沿主幹倒回起點的估計時間。

| 停止原因 | 判讀 |
| --- | --- |
| returned_to_y | 已辨識 Y 字分叉並停車 |
| acquisition_timeout / route_exhausted | 起步未確認黑線，已達尋線時限或無可用的支線紀錄 |
| edge_lost | 出框修正逾時或無法安全延續回放 |
| no_candidate / line_exits_side / ambiguous | 看不到可靠的近端黑線 |
| stale_frame / reverse_timeout | 影格過期或回程超時 |

行駛中若黑線從同一側出框，仍有同側線段時最多修正 0.40 秒。完全看不到線時，只有回放仍在支線上才允許回正直退，最多 0.22 秒。回放結束後若失去黑線就停車。相機異常和馬達 watchdog 仍會中止驅動。
