# IoTfinalProject 交接給下一位 Codex

更新：2026-12-17。這份文件供換電腦後快速接續工作。專案目前優先完成 Raspberry Pi 小車的**相機黑線循跡**；MQTT 派車、收垃圾、回站與倒垃圾留待循跡能穩定運作後處理。

## 先知道的狀態

- 車是 Raspberry Pi 3 Model B，CSI Camera Module v2.1（IMX219）。馬達接 M4，MG996R 轉向舵機接 Servo 7，控制板使用 PCA9685 `0x60`、50 Hz。使用者已用 `drive-check` 確認**正 throttle 讓車前進、正 steering 讓前輪略向右轉**；接線細節見 [硬體文件](car/docs/car_hardware.md)。
- 相機已往下調整。使用者用尺測得畫面下緣約能看到前輪前方 **16 公分**的地面。賽道原為紙上畫的黑線，2026-12-17 換成黑色膠帶；尚未提供彎道實拍。
- 已在 RPi 以 `320×240`、目標 15 FPS 連續取像，先前短測約 14.99 FPS。使用者已在 RPi 執行 `python -m navigation.camera.tools.inspect_line --input data/raw_images`，直線樣本的置中、偏左、偏右和失線輸出符合初步預期。偏左的新角度照片中，黑線從畫面左側離開近處視野，結果為 `line_exits_side`、`near_visible=false`。
- 程式已加入 `python main.py follow-line` 即時辨識與 `--drive` 短時間驅動模式。使用者第一次以黑色膠帶試跑時，兩種模式的第一個影格都回報 `no_candidate`，車未移動。Codex 透過 SSH 取一張膠帶照片：膠帶在偵測區平均寬約 62 像素，舊上限約 19 像素，故被排除。已將 `max_mean_width_ratio` 從 `0.06` 調到 `0.25`，本機用該實拍照重測得到 `found=true`、`near_visible=true`、`offset≈-0.15`；12 項本機測試通過。**修正後尚未在 RPi 上重測，也尚未實車跟線或轉彎**。

## 檔案閱讀順序

| 順序 | 檔案 | 先讀的理由 |
| --- | --- | --- |
| 1 | [car/plan.md](car/plan.md) | 階段、已知缺口與下一步 |
| 2 | [car/docs/line_following.md](car/docs/line_following.md) | RPi 指令、影像樣本、跟線試跑步驟和停車條件 |
| 3 | [car/docs/car_hardware.md](car/docs/car_hardware.md) | 實際接線、通道及已確認的控制方向 |
| 4 | [car/README.md](car/README.md)、[car/requirement.txt](car/requirement.txt) | 專案架構、RPi 安裝與虛擬環境 |
| 5 | [car/main.py](car/main.py) | CLI 入口：`drive-check`、`follow-line`、`--drive` |
| 6 | [car/navigation/camera/capture.py](car/navigation/camera/capture.py)、[line_detector.py](car/navigation/camera/line_detector.py) | Picamera2 影格與黑線位置；先理解 `found` 和 `near_visible` |
| 7 | [car/navigation/navigator.py](car/navigation/navigator.py)、[controller.py](car/navigation/controller.py)、[safety.py](car/navigation/safety.py) | 即時迴圈、比例轉向、影格期限及馬達 watchdog |
| 8 | [car/navigation/actuators/drive.py](car/navigation/actuators/drive.py)、[car/tests/](car/tests/) | 馬達／舵機限制與目前的行為測試 |

[car/car.py](car/car.py) 是助教範例，保留作硬體通道參考；正式執行入口是 `car/main.py`。相機診斷與離線工具放在 `car/navigation/camera/tools/`。

## 接下來直接做

1. 確認 RPi 上的程式已包含 `line_detector.py` 的膠帶寬度修正（`max_mean_width_ratio=0.25`）。使用者自行處理 Git 同步；Codex 不代為執行 Git 指令。RPi 專案位置：`/home/trashcar/Downloads/IoTfinalProject/car`；虛擬環境：`~/venvs/iotfinalproject-car`。
2. 車對準黑線，先跑**相機模式**。確認線在畫面右側時 `offset`、`steering` 為正；在左側時為負。
3. 車輪架空，跑 2 秒 `--drive`，確認前輪修正方向和馬達前進方向。再放到地面，先跑 3 秒直線，接著畫**平緩彎道**測轉彎。讓線在畫面下緣保持可見；若出現 `line_exits_side`，程式會停車。
4. 記下每次輸出的 `offset`、`steering`、停止原因和實際車輛動作。轉向不足先試 `--kp 24`；左右擺動先試 `--kp 12` 或稍降 throttle。一次只改一個參數，再依結果修改控制器或辨識器。

在 RPi 的指令：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python main.py follow-line --duration 3
python main.py follow-line --drive --duration 2 --throttle 0.10 --kp 18
python main.py follow-line --drive --duration 3 --throttle 0.10 --kp 18
```

第二行先在車輪架空時執行；確認後才在地面執行第三行。`--drive` 才會啟動馬達。跟線 throttle 限於 `0.09`～`0.15`、舵機偏移限於 ±22°、單次時間上限 10 秒。失線、近處看不到線、影格過期或中斷會停止馬達；人仍須在旁能立即斷電。

## 程式與資料入口

```text
main.py follow-line
  → navigation/camera/capture.py       取得 Picamera2 影格
  → navigation/camera/line_detector.py 取得黑線位置與近處可見性
  → navigation/navigator.py            檢查影格、結束條件
  → navigation/controller.py           將偏移量換成轉向角度
  → navigation/safety.py               命令逾時時停車
  → navigation/actuators/drive.py      實際控制 M4 與 Servo 7
```

- 相機速度檢查：`python -m navigation.camera.tools.check_camera --frames 60`
- 拍攝資料：`python -m navigation.camera.tools.capture_dataset --scenario centered --count 1`
- 離線檢查：`python -m navigation.camera.tools.inspect_line --input data/raw_images`
- 本機或 RPi 的 Python 測試：從 `car/` 執行 `python -m unittest discover -s tests`

原始照片在 RPi 的 `car/data/raw_images/`，標註圖與逐張 JSONL 在 `car/data/line_debug/`。兩個目錄的產出都被忽略，不會隨 Git 同步到新電腦。若新電腦需要看照片，從 RPi 另行讀取或複製。宿舍網路上 RPi 曾使用 `trashcar@192.168.31.230`；這是 DHCP 位址，換網路或重連後先在 RPi 查目前 IP。SSH/GitHub 私鑰不要放進交接文件或專案打包檔。

## 使用者的 Git 與本機資料規則

- **Codex 不得代使用者執行任何 Git 指令**，包括只讀的狀態／歷史查詢、加入、提交、拉取及推送。除非使用者日後明確修改這項要求，所有 Git 操作只提供建議指令，由使用者自己執行。
- `.local_codex/` 和 `.localCodex/` 是本機專用資料夾，**不得加入、提交或推送至任何 Git 倉庫**。換電腦若需要其中筆記，請私下傳輸並維持排除。這份根目錄文件已記錄關鍵限制，因此下一位 Codex 即使沒有該資料夾，也要遵守。
- 每次修改專案檔案後，回覆中提供可複製的 `cd`、僅列本次明確檔案的 `git add -- ...`、以及同時包含 title 和 body 的 `git commit -m "..." -m "..."`。不要建議 `git add .` 或 `git add -A`。
