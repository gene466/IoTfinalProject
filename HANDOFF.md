# IoTfinalProject 交接給下一位 Codex

更新：2026-12-17。這份文件供換電腦後快速接續工作。專案目前優先完成 Raspberry Pi 小車的**相機黑線循跡**；MQTT 派車、收垃圾、回站與倒垃圾留待循跡能穩定運作後處理。

## 先知道的狀態

- 車是 Raspberry Pi 3 Model B，CSI Camera Module v2.1（IMX219）。馬達接 M4，MG996R 轉向舵機接 Servo 7，控制板使用 PCA9685 `0x60`、50 Hz。使用者已用 `drive-check` 確認**正 throttle 讓車前進、正 steering 讓前輪略向右轉**；接線細節見 [硬體文件](car/docs/car_hardware.md)。
- 目前鏡頭檔位的畫面下緣約能看到前輪前方 **16 公分**的地面。賽道已換成地板黑色膠帶，右下是尖銳 90° 彎；使用者將於下一次對話前把鏡頭調高一個檔位，請先檢查新視角，不要沿用舊視角的距離判斷。
- 已在 RPi 以 `320×240`、目標 15 FPS 連續取像，先前短測約 14.99 FPS。使用者已在 RPi 執行 `python -m navigation.camera.tools.inspect_line --input data/raw_images`，直線樣本的置中、偏左、偏右和失線輸出符合初步預期。偏左的新角度照片中，黑線從畫面左側離開近處視野，結果為 `line_exits_side`、`near_visible=false`。
- `python main.py follow-line` 已在 RPi 實車短測：直線可前進並修正；右下直角仍失線。+30° 舵機命令比 +22° 明顯更右偏，架空無卡住或異音，落地可右轉。固定 +22°、throttle 0.15 兩秒前進約 20 多公分；直角試跑 `0.15`、`kp 30` 時，使用者觀察車轉約 60–70°，最後在底部橫線下方約 20 公分。
- 最後一次原角度試跑：第 20 幀出現右轉提示，第 24 幀失線，第 66 幀因角落逾時停車。`data/line_debug/corner_drive_5/` 有完整標註影格。之後加入「角落連續失線 0.5 秒即停」保護，已在 RPi 通過 17 項測試，**尚未再做移動實測**。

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

1. 使用者自行調高鏡頭一個檔位後，把車放在右側直線、前輪距右下直角約 35–40 公分處。先以相機工具拍照，確認畫面上方已看到直角橫線，且直線膠帶仍延伸到畫面下緣。若兩者不能同時看見，先討論視角與控制取捨。
2. 不開馬達跑 `follow-line --duration 2 --debug-dir ...`，查看 `corner_direction`、`offset`、`near_visible` 是否符合新視角。舊角度的角落提示與 ROI 不能直接假設適用。用 `inspect_line` 檢查新照片；必要時調 `line_detector.py` 的 ROI 或角落條件。
3. 靜態與相機模式通過後，再在人站旁邊的條件下做短時間 `--drive`。每次記錄提示幀、失線幀、停車原因和車身相對底部橫線的位置。若車看不到線，請使用者放回起點後才做下一次移動測試。
4. RPi 專案：`/home/trashcar/Downloads/IoTfinalProject/car`；虛擬環境：`~/venvs/iotfinalproject-car`。本機程式已由 Codex 直接 SCP 到 RPi 作試跑，但 **Git 同步由使用者自行處理**，Codex 不執行任何 Git 指令。

在 RPi 的指令：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python -m navigation.camera.tools.capture_dataset --scenario new_angle_corner --count 1
python -m navigation.camera.tools.inspect_line --input data/raw_images
python main.py follow-line --duration 2 --debug-dir data/line_debug/new_angle_dry
```

上述三行都不啟動馬達。`--drive` 才會移動；跟線 throttle 限於 `0.09`～`0.15`、正式舵機命令偏移限於 ±30°、單次時間上限 10 秒。一般失線立即停車；角落提示期間若近端線連續消失超過 0.5 秒也會停車。人仍須在旁能立即斷電。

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
