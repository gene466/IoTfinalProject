# 黑線循跡：相機取像、資料集與離線辨識

目前已建立低解析度連續取像、影像採集及離線黑線偵測工具；這些工具**不會控制馬達或舵機**。`main.py follow-line` 另提供短時間的即時跟線原型，只有加上 `--drive` 才會移動。`320×240`、`15 FPS` 是測試起點，不是本車已驗證的最佳設定。

## 已確認的環境與資料（截至 2026-12-17）

| 項目 | RPi 上查到的狀態 |
| --- | --- |
| 主控與 OS | Raspberry Pi 3 Model B、Debian 13（trixie）、aarch64 |
| Python | 3.13.5；現有 `~/venvs/iotfinalproject-car` 虛擬環境可使用系統套件 |
| 相機 | Camera Module v2.1（IMX219），`rpicam-hello --list-cameras` 可辨識，單張 JPG 已由使用者實測成功 |
| 相機軟體 | rpicam-apps 1.15.0、libcamera 0.8.0+rpt20261104、`python3-picamera2` 0.3.39 |
| 影像套件 | `python3-numpy` 2.2.4，現有虛擬環境可匯入 Picamera2、NumPy、libcamera；OpenCV（`cv2`）目前未安裝 |
| 賽道 | 2026-12-16 已用紙上畫線採集置中、偏左、偏右與失線照片；2026-12-17 換成黑色膠帶，仍沒有彎道樣本 |

Picamera2、NumPy 與 libcamera 由 Raspberry Pi OS 的 APT 套件提供；現有虛擬環境使用 `--system-site-packages`，可直接匯入。取像與採集不需要 OpenCV；在 RPi 執行離線辨識前，安裝 `python3-opencv` 並檢查 `import cv2`。不要用 `pip` 混裝另一份 libcamera binding。

## 目前取像實測

2026-12-14 在 RPi 上以 `320×240`、目標 `15 FPS`、`RGB888`、`queue=False`，暖機 1 秒後連續取得 60 張影格；沒有保存、檢視或傳出畫面，也沒有控制馬達。觀察到陣列形狀 `(240, 320, 3)`、接收速率約 `14.99 FPS`、影格間隔中位數 `66.7 ms`、最大 `67.8 ms`，60 張皆有 `SensorTimestamp`。這是**一次短時間取像測量**，不代表加上影像辨識後仍能維持相同速度，也不是長時間穩定性測試。

另以同一取像模組在 RPi 的暫存目錄保存一張 JPG（約 13 KB），確認 Picamera2 的 `request.save()` 可用；暫存照片已在測試結束時移除。之後使用者已在紙上畫直線並採集照片；畫面左右與色彩通道的實體方向仍需校準。

## 連續取像檢查

在 RPi 執行，不開預覽、不保存影像，也不啟動馬達：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python -m navigation.camera.tools.check_camera --frames 60 --width 320 --height 240 --fps 15
```

工具會顯示實際影像尺寸、NumPy 陣列形狀、取得影格的平均 FPS、影格間隔與部分 metadata。這些是**取像迴圈測量值**，不是整體循跡控制的 FPS 或延遲保證。若要改解析度或目標幀率，可調整命令列參數；需在實機比較結果。

`navigation/camera/capture.py` 使用 Picamera2 的單一 video stream、`queue=False`，每次從**同一個 request**取得影像與 metadata，複製影像後才釋放 request。記錄的 `SensorTimestamp` 與主機 `monotonic_ns` 先保留原值；時鐘基準未核對前不可直接相減當成影格年齡。

## 採集賽道影像

相機固定後，記錄相機離地高度、俯仰角、黑線寬度、地面材質與照明。每個情境採一組影像，例如：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python -m navigation.camera.tools.capture_dataset --scenario centered --count 10 --width 320 --height 240 --fps 15 --interval 0.5
python -m navigation.camera.tools.capture_dataset --scenario left --count 10
python -m navigation.camera.tools.capture_dataset --scenario right --count 10
python -m navigation.camera.tools.capture_dataset --scenario no_line --count 10
```

`--scenario` 可使用英數字、`-`、`_`；`--output-dir` 可指定其他輸出目錄。預設每組資料儲存在 `car/data/raw_images/<scenario>_<時間戳>/`：

- `frame_0001.jpg` 等原始影像。
- `frames.jsonl`：每張影像的檔名、尺寸、影格編號、感測器與主機時間戳、曝光、增益，以及相機回傳的完整 metadata。
- `session.json`：情境名稱、要求的解析度、FPS、張數與採樣間隔。

資料集目錄已排除版本控制。這是**採樣工具**，每張圖會編碼並寫入磁碟，不應拿其速度代表未來即時循跡效能。可依賽道情況繼續採集中央、偏左、偏右、左右彎、陰影、失線與雜物等情境。

2026-12-16 使用者將相機往下調後，尺子測試顯示畫面下緣約能看到前輪前方 16 公分的地面。新角度已有各一張乾淨的 `centered_after_tilt`、`left_after_tilt`、`right_after_tilt`、`no_line_after_tilt`；較早的 `center_after_tilt` 照片內有尺子緊貼黑線，僅當干擾案例使用。新視角的偏左線在畫面左側出框，近處已看不到線。

## 離線黑線辨識（Phase 2 起點）

在 RPi 更新到包含 `navigation/camera/line_detector.py` 的程式後，安裝 Debian 的 [python3-opencv](https://packages.debian.org/trixie/python3-opencv)，並在原本的虛擬環境執行：

```bash
sudo apt install python3-opencv
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python -c "import cv2; print(cv2.__version__)"
python -m navigation.camera.tools.inspect_line --input data/raw_images
```

工具會讀取資料集中的 JPG，將帶有 ROI、影像中心、偵測框與偏移量的 overlay 寫到 `data/line_debug/`，逐張結果寫到 `data/line_debug/results.jsonl`。該目錄已排除版本控制。`--input` 也可指定單張 JPG；`--roi-top 0.45` 可調整偵測區域的上邊界，數值為影像高度比例。

目前偵測器以影像下方 ROI 的灰階亮度、Otsu 閾值與背景對比上限產生黑色遮罩，再選取狹長且連續的候選區域。`offset` 以畫面中心為 0，負值表示線在**影像左側**，正值表示線在**影像右側**。`found` 只表示影像中找到候選線；`near_visible=false` 或 `reason=line_exits_side` 表示它已從側邊離開畫面，近處無線可用，未來控制流程不得直接把這個位置當成安全的循跡命令。沒有候選線或多個相近候選線時會回報失敗原因。

目前在本機用兩個角度的實拍照片做初步檢查：新角度的置中與偏右回報正確方向；偏左回報 `line_exits_side` 與負偏移；失線照片回報 `no_candidate`。使用者也已在 RPi 對資料集執行離線工具。這些照片數量太少，不能計算可靠辨識率，也沒有驗證 RPi 上的即時辨識速度；目前先進行短時間直線與平緩彎道試跑，光照與雜物測試留待基本轉彎成功後。

## 首次採樣後要核對

1. 在實際賽道上檢查黑線是否同時出現在畫面近端與較遠處，並記錄車體是否遮擋。
2. 在畫面左右放明確標記，確認相機影像是否鏡像；用紅、綠、藍標記核對 NumPy 陣列通道順序。`RGB888` 是相機配置名稱，不能只憑名稱推定陣列排列。
3. 檢查儲存 JPG 的方向、裁切與原始影格尺寸是否符合預期。
4. 記錄實際取得的 FPS、影格間隔、曝光及不同照明下的畫面；必要時比較解析度與安裝角度。

目前只有少量直線樣本，不能宣稱黑線辨識率、控制週期或跟線能力已通過驗收。使用者希望先試跑，所以下面提供有明確時間上限的循跡原型；即時效能與實車跟線效果仍待測。

## 即時跟線短試跑

使用者已用 `drive-check` 確認：正 throttle 讓車前進，正 steering 讓前輪略向右轉。照片的 `offset` 正值代表線在影像右側，因此首版控制器用正角度向右修正。先把車對準黑線，確保前方有足夠紙張與空間，且旁邊有人能立即關閉馬達電源。

2026-12-17 首次以黑色膠帶跑 `follow-line`，第一個影格回報 `no_candidate`。實拍膠帶在偵測區的平均寬度約 62 像素，超過舊版 19 像素的上限；已把預設寬度上限放寬至影像寬度的 25%。同一張實拍照片在本機重測為 `found=true`、`near_visible=true`、`offset≈-0.15`。需把此版程式同步到 RPi 後重新測試；此結果尚不代表車已能跟著膠帶移動。

將程式更新到 RPi 後，先**不加 `--drive`**看即時判斷；車不會動：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python main.py follow-line --duration 3
```

輸出應連續顯示 `offset` 和 `steering`。把黑線放在影像右側時，兩者應為正；放左側時應為負。若一開始就出現 `no_candidate` 或 `line_exits_side`，先把車重新對準線；後者表示線在畫面近處已出框。

接著把車輪架空，先執行短試跑，確認轉向和馬達同時依畫面變化。最後在地面上試兩三秒，先從直線接到**平緩彎道**，讓黑線在畫面下緣保持可見：

```bash
python main.py follow-line --drive --duration 2 --throttle 0.10 --kp 18
python main.py follow-line --drive --duration 3 --throttle 0.10 --kp 18
```

第二行只在第一行架空測試正常後、車放到地面時執行。`--drive` 才會啟動馬達；持續時間上限 10 秒，跟線 throttle 限於 `0.09`～`0.15`，舵機仍限於 ±22°。`--kp` 是偏移量對應的轉向角度：車轉得太慢可先試 `--kp 24`；左右來回擺動則試 `--kp 12` 或降低 throttle。每次只調一個參數並觀察結果。

若沒有線、線在近處出框、影格處理超過 0.25 秒或程式發生例外，控制流程會停止馬達；控制迴圈超過約 0.35 秒沒有新命令時，背景 watchdog 也會嘗試停止馬達。這些是軟體保護，仍需人在旁邊能立即斷電。第一次測試若線突然偏出畫面，車會停下；重新放回線上，再用更平緩的彎道或較低速度測試。
