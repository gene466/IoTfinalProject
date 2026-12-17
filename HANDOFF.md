# IoTfinalProject 交接給下一位 Codex

更新：2026-12-18。這份文件供換電腦後快速接續工作。專案目前優先完成 Raspberry Pi 小車的**相機黑線循跡**；MQTT 派車、收垃圾、回站與倒垃圾留待循跡能穩定運作後處理。

## 先知道的狀態

- 車是 Raspberry Pi 3 Model B，CSI Camera Module v2.1（IMX219）。馬達接 M4，MG996R 轉向舵機接 Servo 7，控制板使用 PCA9685 `0x60`、50 Hz。使用者已用 `drive-check` 確認**正 throttle 讓車前進、正 steering 讓前輪略向右轉**；接線細節見 [硬體文件](car/docs/car_hardware.md)。
- 鏡頭已調回最朝地面的檔位。舊的尖銳 90° U 形已換成黑色膠帶 Y 字賽道；舊 U 彎的失敗紀錄見 [循跡文件](car/docs/line_following.md)。
- `main.py follow-line --branch left|right` 已可從命令列選 Y 字支線，未來 MQTT 可把路線傳給 `follow_line(..., branch=...)`。2026-12-18 實車從中央直線距交會點約 40–45 公分出發，`--throttle 0.15 --kp 30`：左支線約 3.08 秒、右支線約 4.29 秒，現場確認兩側都走到各自的膠帶末端。右支線貼線程度較好；末端因 `no_candidate` 自動停車。操作見 [Y 字分岔文件](car/docs/y_branching.md)。
- RPi Camera Module v2.1 可用，取像 `320×240`、目標 15 FPS。直線偏移可自動修正，不用要求使用者把車精準置中。+30° 舵機命令已確認能右轉，架空時無卡住或異音；左轉也已實車驗證。

## 檔案閱讀順序

| 順序 | 檔案 | 先讀的理由 |
| --- | --- | --- |
| 1 | [car/plan.md](car/plan.md) | 階段、已知缺口與下一步 |
| 2 | [car/docs/y_branching.md](car/docs/y_branching.md)、[car/docs/line_following.md](car/docs/line_following.md) | 現行 Y 字選路命令；舊循跡實驗紀錄 |
| 3 | [car/docs/car_hardware.md](car/docs/car_hardware.md) | 實際接線、通道及已確認的控制方向 |
| 4 | [car/README.md](car/README.md)、[car/requirement.txt](car/requirement.txt) | 專案架構、RPi 安裝與虛擬環境 |
| 5 | [car/main.py](car/main.py) | CLI 入口：`drive-check`、`follow-line --branch left|right --drive` |
| 6 | [car/navigation/camera/capture.py](car/navigation/camera/capture.py)、[line_detector.py](car/navigation/camera/line_detector.py) | Picamera2 影格與黑線位置；先理解 `found` 和 `near_visible` |
| 7 | [car/navigation/navigator.py](car/navigation/navigator.py)、[controller.py](car/navigation/controller.py)、[safety.py](car/navigation/safety.py) | 即時迴圈、比例轉向、影格期限及馬達 watchdog |
| 8 | [car/navigation/actuators/drive.py](car/navigation/actuators/drive.py)、[car/tests/](car/tests/) | 馬達／舵機限制與目前的行為測試 |

[car/car.py](car/car.py) 是助教範例，保留作硬體通道參考；正式執行入口是 `car/main.py`。相機診斷與離線工具放在 `car/navigation/camera/tools/`。

## 接下來直接做

1. Y 字路線選擇已完成。下一步可改善左支線的貼線程度，並在不同起點重複驗證；不要把 7 秒命令因膠帶末端而提前停車誤判為分岔失敗。
2. 接 MQTT 時讓收到的 `left`／`right` 呼叫現有 `follow_line(..., branch=...)` 介面；先明確定義無效訊號、重複訊號與行駛中的新訊號如何處理。
3. 若更改膠帶、鏡頭或速度，先用不開馬達的 `follow-line --branch ... --duration 2 --debug-dir ...` 檢查，再由人在旁做短時間 `--drive` 實測。每次記錄分岔幀、失線幀、停車原因與實際位置。
4. RPi 專案：`/home/trashcar/Downloads/IoTfinalProject/car`；虛擬環境：`~/venvs/iotfinalproject-car`。本機程式已由 Codex 直接 SCP 到 RPi 作試跑，但 **Git 同步由使用者自行處理**，Codex 不執行任何 Git 指令。

在 RPi 的指令：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python main.py follow-line --branch left --duration 2 --debug-dir data/line_debug/y_left_dry
python main.py follow-line --branch right --duration 2 --debug-dir data/line_debug/y_right_dry
```

上述命令不啟動馬達。`--drive` 才會移動；跟線 throttle 限於 `0.09`～`0.15`、正式舵機命令偏移限於 ±30°、單次時間上限 10 秒。Y 字模式失線或到達膠帶末端會立即停車。人仍須在旁能立即斷電。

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
