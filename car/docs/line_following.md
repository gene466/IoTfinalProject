# 黑線循跡：Phase 1 相機取像與資料集

目前先建立低解析度連續取像與影像採集工具。這個階段**不會控制馬達或舵機**；黑線辨識和閉迴路控制會在取得實際賽道影像後再做。`320×240`、`15 FPS` 是測試起點，不是本車已驗證的最佳設定。

## 已確認的環境（2026-12-14）

| 項目 | RPi 上查到的狀態 |
| --- | --- |
| 主控與 OS | Raspberry Pi 3 Model B、Debian 13（trixie）、aarch64 |
| Python | 3.13.5；現有 `~/venvs/iotfinalproject-car` 虛擬環境可使用系統套件 |
| 相機 | Camera Module v2.1（IMX219），`rpicam-hello --list-cameras` 可辨識，單張 JPG 已由使用者實測成功 |
| 相機軟體 | rpicam-apps 1.15.0、libcamera 0.8.0+rpt20261104、`python3-picamera2` 0.3.39 |
| 影像套件 | `python3-numpy` 2.2.4，現有虛擬環境可匯入 Picamera2、NumPy、libcamera；OpenCV（`cv2`）目前未安裝 |
| 賽道 | 相機已固定，但尚無黑線賽道，故尚未採集或驗證黑線樣本 |

Picamera2、NumPy 與 libcamera 由 Raspberry Pi OS 的 APT 套件提供；現有虛擬環境使用 `--system-site-packages`，可直接匯入。Phase 1 不需要 OpenCV；離線黑線辨識開始前再安裝 `python3-opencv` 並檢查 `import cv2`。不要用 `pip` 混裝另一份 libcamera binding。

## 目前取像實測

2026-12-14 在 RPi 上以 `320×240`、目標 `15 FPS`、`RGB888`、`queue=False`，暖機 1 秒後連續取得 60 張影格；沒有保存、檢視或傳出畫面，也沒有控制馬達。觀察到陣列形狀 `(240, 320, 3)`、接收速率約 `14.99 FPS`、影格間隔中位數 `66.7 ms`、最大 `67.8 ms`，60 張皆有 `SensorTimestamp`。這是**一次短時間取像測量**，不代表加上影像辨識後仍能維持相同速度，也不是長時間穩定性測試。

另以同一取像模組在 RPi 的暫存目錄保存一張 JPG（約 13 KB），確認 Picamera2 的 `request.save()` 可用；暫存照片已在測試結束時移除。實際賽道尚未備妥，因此沒有採集黑線資料集或驗證畫面左右與色彩通道。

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

有實際賽道後，先固定相機並記錄相機離地高度、俯仰角、黑線寬度、地面材質與照明。每個情境採一組影像，例如：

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

## 首次採樣後要核對

1. 在實際賽道上檢查黑線是否同時出現在畫面近端與較遠處，並記錄車體是否遮擋。
2. 在畫面左右放明確標記，確認相機影像是否鏡像；用紅、綠、藍標記核對 NumPy 陣列通道順序。`RGB888` 是相機配置名稱，不能只憑名稱推定陣列排列。
3. 檢查儲存 JPG 的方向、裁切與原始影格尺寸是否符合預期。
4. 記錄實際取得的 FPS、影格間隔、曝光及不同照明下的畫面；必要時比較解析度與安裝角度。

目前尚無賽道影像，因此不能宣稱黑線辨識率、控制週期或跟線能力已通過驗收。下一階段應先用採集資料做**離線**黑線偵測，再考慮把辨識結果接到移動控制。
