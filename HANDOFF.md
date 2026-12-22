# IoTfinalProject 交接給下一位 Codex

更新：2026-12-22。這份文件供換電腦後快速接續工作。Raspberry Pi 小車已能以相機追蹤黑色膠帶並選擇 Y 字支線；使用者已回報最新版本實車可以跑。雲端派車、垃圾桶倒桶與垃圾車 Servo 4 的 MQTT 介面已接入，詳見下方實測進度。

## 先知道的狀態

- 車是 Raspberry Pi 3 Model B，CSI Camera Module v2.1（IMX219）。馬達接 M4，MG996R 轉向舵機接 Servo 7，控制板使用 PCA9685 `0x60`、50 Hz。使用者已用 `drive-check` 確認**正 throttle 讓車前進、正 steering 讓前輪略向右轉**；接線細節見 [硬體文件](car/docs/car_hardware.md)。
- 鏡頭已調回最朝地面的檔位。舊的尖銳 90° U 形已換成黑色膠帶 Y 字賽道；舊 U 彎的失敗紀錄見 [循跡文件](car/docs/line_following.md)。
- `main.py follow-line --branch left|right` 可從命令列選 Y 字支線，未來 MQTT 可把路線傳給 `follow_line(..., branch=...)`。2026-12-18 的較早版本已實車確認左右兩側都能走到膠帶末端；其後鏡頭位置改動，曾多次在 Y 字頭失線。2026-12-19 改以選定支線的擬合路徑和 PID 控制轉向後，使用者回報**最新版本實車可以跑**。這次回報未附新逐幀紀錄，最新版本左右兩側的實際終點與停車原因尚未記下。操作與修改脈絡見 [Y 字分岔文件](car/docs/y_branching.md)。
- RPi Camera Module v2.1 可用，取像 `320×240`、目標 15 FPS。直線偏移可自動修正，不用要求使用者把車精準置中。+30° 舵機命令已確認能右轉，架空時無卡住或異音；左轉也已實車驗證。
- 2026-12-19 的新鏡頭照片將 320 像素畫面的循跡零點校準到 x=122。Y 字辨識器從選定支線的多個影像高度擬合路徑，算出控制用 `path_offset` 和影像斜率 `heading`；PID 使用 `path_offset`，原始 `offset` 留作診斷。標註圖的洋紅線是支線及其延長線，青色圓點是控制目標。分岔時會依斜率提前轉向，轉向需求大時將 throttle 從設定值逐步降至不高於 `0.10`。新版本在 RPi 上通過 30 項 Python 測試，左右舊試跑影格已離線回放；使用者其後完成實車試跑並回報可跑。

## 檔案閱讀順序

| 順序 | 檔案 | 先讀的理由 |
| --- | --- | --- |
| 1 | [car/plan.md](car/plan.md) | 階段、已知缺口與下一步 |
| 2 | [car/docs/y_branching.md](car/docs/y_branching.md)、[car/docs/line_following.md](car/docs/line_following.md) | 現行 Y 字選路命令；舊循跡實驗紀錄 |
| 3 | [car/docs/car_hardware.md](car/docs/car_hardware.md) | 實際接線、通道及已確認的控制方向 |
| 4 | [car/README.md](car/README.md)、[car/requirement.txt](car/requirement.txt) | 專案架構、RPi 安裝與虛擬環境 |
| 5 | [car/main.py](car/main.py) | CLI 入口：`drive-check`、`follow-line --branch left|right --drive` |
| 6 | [car/navigation/camera/capture.py](car/navigation/camera/capture.py)、[line_detector.py](car/navigation/camera/line_detector.py) | Picamera2 影格、黑線位置及擬合支線；先理解 `found`、`near_visible`、`path_offset` |
| 7 | [car/navigation/navigator.py](car/navigation/navigator.py)、[controller.py](car/navigation/controller.py)、[safety.py](car/navigation/safety.py) | 支線切換、PID 轉向、影格期限及馬達 watchdog |
| 8 | [car/navigation/actuators/drive.py](car/navigation/actuators/drive.py)、[car/tests/](car/tests/) | 馬達／舵機限制與目前的行為測試 |

[car/car.py](car/car.py) 是助教範例，保留作硬體通道參考；正式執行入口是 `car/main.py`。相機診斷與離線工具放在 `car/navigation/camera/tools/`。

## 接下來直接做

1. 使用者已回報最新版本實車可跑。若要記錄此次效果，保存左右各一次 `--debug-dir` 的逐幀結果、實際終點與停車原因，再與 2026-12-18 較早版本的到站結果對照。`no_candidate` 既可能是膠帶末端，也可能是中途失線，需看現場位置或原始影格。
2. 接 MQTT 時讓收到的 `left`／`right` 呼叫現有 `follow_line(..., branch=...)` 介面；先明確定義無效訊號、重複訊號與行駛中的新訊號如何處理。
3. 若更改膠帶、鏡頭或速度，先用不開馬達的 `follow-line --branch ... --duration 2 --debug-dir ...` 檢查，再由人在旁做短時間 `--drive` 實測。每次記錄分岔幀、支線 `path_offset`、失線幀、停車原因與實際位置。
4. RPi 專案：`/home/trashcar/Downloads/IoTfinalProject/car`；虛擬環境：`~/venvs/iotfinalproject-car`。本機程式已由 Codex 直接 SCP 到 RPi 作試跑，但 **Git 同步由使用者自行處理**，Codex 不執行任何 Git 指令。

在 RPi 的指令：

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate
python main.py follow-line --branch left --duration 2 --debug-dir data/line_debug/y_left_dry
python main.py follow-line --branch right --duration 2 --debug-dir data/line_debug/y_right_dry
```

上述命令不啟動馬達。`--drive` 才會移動；跟線 throttle 參數限於 `0.09`～`0.15`，Y 字轉向時可能自動降速；正式舵機命令偏移限於 ±30°、單次時間上限 10 秒。Y 字模式失線或到達膠帶末端會立即停車。人仍須在旁能立即斷電。

## 程式與資料入口

```text
main.py follow-line
  → navigation/camera/capture.py       取得 Picamera2 影格
  → navigation/camera/line_detector.py 取得黑線、選定支線的擬合路徑與目標 offset
  → navigation/navigator.py            切換支線、檢查影格及停車條件
  → navigation/controller.py           以 PID 將目標偏移量換成轉向角度
  → navigation/safety.py               命令逾時時停車
  → navigation/actuators/drive.py      實際控制 M4 與 Servo 7
```

- 相機速度檢查：`python -m navigation.camera.tools.check_camera --frames 60`
- 拍攝資料：`python -m navigation.camera.tools.capture_dataset --scenario centered --count 1`
- 離線檢查：`python -m navigation.camera.tools.inspect_line --input data/raw_images`
- 本機或 RPi 的 Python 測試：從 `car/` 執行 `python -m unittest discover -s tests`

原始照片在 RPi 的 `car/data/raw_images/`，若指定 `--debug-dir` 則標註圖、原始影格與逐張 JSONL 存在該目錄。`car/data/` 被忽略，不會隨 Git 同步；若將 debug 目錄指定在 `car/` 根目錄，交接前需確認不要誤納入版本控制。若新電腦需要看照片，從 RPi 另行讀取或複製。2026-12-19 這台筆電透過 `trashcar@192.168.50.243` 登入 RPi；宿舍網路曾使用 `trashcar@192.168.31.230`。這些位址可能隨網路改變，連不上時先查 RPi 目前 IP。SSH/GitHub 私鑰不要放進交接文件或專案打包檔。

## 使用者的 Git 與本機資料規則

- **Codex 不得代使用者執行任何 Git 指令**，包括只讀的狀態／歷史查詢、加入、提交、拉取及推送。除非使用者日後明確修改這項要求，所有 Git 操作只提供建議指令，由使用者自己執行。
- `.local_codex/` 和 `.localCodex/` 是本機專用資料夾，**不得加入、提交或推送至任何 Git 倉庫**。換電腦若需要其中筆記，請私下傳輸並維持排除。這份根目錄文件已記錄關鍵限制，因此下一位 Codex 即使沒有該資料夾，也要遵守。
- 每次修改專案檔案後，回覆中提供可複製的 `cd`、僅列本次明確檔案的 `git add -- ...`、以及同時包含 title 和 body 的 `git commit -m "..." -m "..."`。不要建議 `git add .` 或 `git add -A`。

## 垃圾桶倒桶流程與未來車端介面（2026-12-19）

本節記錄當時實測與舊距離門檻；**現行倒桶判定與啟動參數以 2026-12-22 的更新章節為準**。

本輪沒有修改 `car/`。使用者的 `POST /collect` 只建立高階收運任務；車到指定垃圾桶對接後，cloud 才透過 MQTT `smartwaste/bins/{bin_id}/command` 發出 `empty`。垃圾桶 Arduino D9 控制底板 servo：0° 關、90° 開；超聲波在 D7。RPi `trashcan/bridge.py` 的 `--empty` 預設 13 cm（底板關、空桶），`--floor` 預設 26 cm（底板開、看到地面），`--full` 預設 5 cm。請按實測修正。連續兩筆距離達兩者中點 19.5 cm 後下 `CLOSE`；關閉後連續兩筆低於中點回報完成。20 秒內無法判定倒空則關底板並報 `empty_timeout`；關閉後 6 秒仍無法判定距離恢復則報 `close_timeout`。這是 demo 的超聲波推定，沒有底板閉合感測器。

未來車端需訂閱 `smartwaste/car/car01/command`。原有 `collect` 指令包含 `task_id`、`target`、`expires_at`。車端依序發佈 `accepted`、`in_progress`，到桶並完成對接時發佈 `docked` 到 `smartwaste/tasks/events`：

```json
{"device_id":"car01","task_id":"<task_id>","target":"bin01","status":"docked","timestamp":"2026-12-19T10:00:00Z"}
```

cloud 核對目前任務與目標桶後，下達 `{"command":"empty","task_id":"<task_id>","command_id":"<task_id>","expires_at":"..."}`。垃圾桶在既有 `smartwaste/bins/{bin_id}/status` 回報 `{"device_id":"bin01","task_id":"<task_id>","command_id":"<task_id>","dump_result":"completed","timestamp":"..."}`；失敗時 `dump_result` 為 `failed` 並附 `reason`。完成後 cloud 才向車端發 `{"command":"depart","task_id":"<task_id>","target":"bin01"}`；失敗時發 `abort`，任務標記 `failed`。車收到 `depart`、完成運輸後再向 `smartwaste/tasks/events` 發 `completed`。垃圾桶完成前送來的車端 `completed` 會被忽略。車端實作時使用相同 task_id，並處理 MQTT QoS 1 的重複訊息。

目前以 [cloud/simulate_car.py](cloud/simulate_car.py) 代替車端：先在 CloudShell 執行 `python3 simulate_car.py --bin-id bin01 --event idle` 建立車端在線狀態；建立 `/collect` 任務後，執行 `python3 simulate_car.py --task-id <task_id> --bin-id bin01 --event arrive`；看到 `depart` 後執行相同指令但改為 `--event completed`。若要模擬車端失敗則用 `--event failed`。此腳本只發車端事件，不操作 `car/`。

2026-12-20 第一台 bin01 實測：底板打開後超聲波穩定讀到 14.9 cm，原假設 26 cm 會使流程在 20 秒後回報 `empty_timeout`。以 `--empty 13 --floor 14.9` 重跑後，cloud 任務記錄 `dump_state=completed`，模擬車回報運輸完成後任務 `status=completed`。這個實測值尚未改成程式預設值；重啟第一台 bridge 時必須明寫 `--floor 14.9`。

第二台垃圾桶固定使用 `bin02`，與 bin01 共用雪梨 `smartwaste` 堆疊，不要另建堆疊，也不要共用 bin01 憑證或 MQTT client ID。第二台 RPi 為 `b12901058@192.168.50.123`（主機名稱 ESPNSE），repo 在 `~/Downloads/IoTfinalProject`，Arduino Uno 在 `/dev/ttyACM0`。已準備 `trashcan/.venv`，5 個垃圾桶單元測試通過；私鑰與 `bin02.csr` 在該 RPi `~/.smartwaste/`，公開 CSR 的筆電副本在本機專用 `.local_codex/bin02.csr`。CloudShell 使用新版 `cloud/setup_bin.py --device bin02 --csr bin02.csr` 取得獨立憑證。第二台的距離設定見下方實測紀錄，不可照搬 bin01 的參數。

2026-12-20 bin02 已取得獨立 IoT 憑證並成功連線。RPi bridge 使用 `--device bin02 --empty 12 --floor 16`（判定中點 14 cm）發送 `smartwaste/bins/bin02/status`，IoT Core 可看到約 12.1–12.2 cm 的關閉讀值。模擬車的任務 `db3ac8614263a49f258c4a8f67051845a948cb6cd6de923ec5f2c1d86ec842be` 在 cloud 記錄 `dump_state=completed`、`status=completed`，證明 bin02 的倒桶回報與模擬運輸流程跑通。`--floor 16` 仍是執行參數，不是程式預設；重啟第二台 bridge 時必須明寫。這筆成功紀錄證明感測器跨過 14 cm 判定門檻，並未另外保存打開時的精確距離序列。

## 垃圾桶倒桶判定更新（2026-12-22）

兩台垃圾桶的 `trashcan/bridge.py` 現在以各自的空桶距離換算 `fill_level`：`bin01` 預設 `--empty 10` cm，`bin02` 預設 `--empty 11.5` cm，`--full` 仍預設 5 cm。`--floor` 已移除。收到 cloud 的 `empty` 後下 `OPEN`，至少等 1 秒，再以開啟後的有效讀值 `fill_level == 0` 判定倒空。達 0% 後保持開啟 1 秒，接著下 `CLOSE` 並回報 `dump_result=completed`。40 秒內未達 0% 時下 `CLOSE` 並回報 `failed:empty_timeout`；不再以關閉後讀值複驗，完成只代表已下達關閉命令。cloud 的倒桶回報期限從 45 秒延長至 90 秒；使用者已在 CloudShell 更新 `smartwaste` stack，狀態為 `UPDATE_COMPLETE`。

日常啟動指令見 [trashcan/README.md](trashcan/README.md)，兩台均不可再帶 `--floor`。`bin01` repo 位於 `~/Desktop/IoTfinalProject`，`bin02` 位於 `~/Downloads/IoTfinalProject`；已將新版 bridge 複製到兩台並以 `--empty 10`／`--empty 11.5` 重啟，兩台皆顯示 `MQTT connection: Success`。上述 2026-12-20 的 `--floor` 數值僅保留為歷史紀錄。實際倒桶流程尚待新條件現場實測。

## 待辦優先級與 left/right/center 控制訊息（2026-12-22）

地圖由下方中央出發，左支線是 `bin01`（`eason`），右支線是 `bin02`（`b12901058`），中央為垃圾集中地。這次只改 cloud；`car/` 未改，車端仍須由同學接入。此前的「精確等於 95 才派車」與 `auto_latched`／80% 重置規則已由持久化待辦取代。此版 stack 已部署；下方新章節記錄後續加上的集中地卸載流程。

桶在 `smartwaste/bins/{bin_id}/status` 回報 `fill_level >= 95` 時，cloud 在 DynamoDB `Requests` 表為該桶建立一筆 `queued` 收運需求。每桶同時只有一筆有效需求，後續心跳更新容量與優先級；94% 跳到 96% 也會建立需求。自動優先級預設為 `100 × 2^((fill_level - 95) / 5)`，可用 CloudFormation 的 `PriorityDoubling` 參數調整倍增所需的百分點數。使用者 `POST /collect` 也加入同一個待辦表，其固定優先級預設為 150，可用 `ManualPriority` 參數調整。若同一桶已有待辦，手動請求會合併到現有 task，優先級取兩者較高值。這兩個數值是部署時的政策參數，目前沒有使用者個別的政策介面。

需求加入、車送來新的 `idle`（`task_id: null`），以及每分鐘定時檢查時，排程器從 `queued` 需求選分數最高且桶在線的一筆，同分時先建立者優先；以 DynamoDB 交易同時將需求改為 `assigned`、任務改為 `requested`、保留空閒的 `car01`，然後發車。車忙、離線、電量低於 20%，或桶離線時，需求仍留在 queue，等下一次排程。這份 queue 不綁車，日後可讓另一台車領取，但目前系統只有 `car01`，**未實作轉派**。

車端訂閱 `smartwaste/car/car01/command`。不論是自動還是使用者提出的任務，派車時都使用：

| 目標 | 車端 MQTT 命令 | 意義 |
| --- | --- | --- |
| `bin01` | `{"command":"left","task_id":"...","target":"bin01","expires_at":"..."}` | 從中央往左桶出發 |
| `bin02` | `{"command":"right","task_id":"...","target":"bin02","expires_at":"..."}` | 從中央往右桶出發 |
| 指定桶倒桶完成後 | `{"command":"center","task_id":"...","target":"bin01 或 bin02","expires_at":"..."}` | 從桶返回中央集中地，並在車端完成卸載 |

車端命令 QoS 1、不保留。`left/right` 的 `expires_at` 是**實際派車後** 30 秒，並非排隊建立時；`center` 是桶完成倒桶後 10 分鐘。車端應拒絕過期訊息，以 `(task_id, command)` 或任務階段去重；回中央與出發使用同一個 `task_id`。**新版建立的**手動任務也改用 `left/right`／`center`，接車端時不要再依舊命令實作；部署時若有舊版手動任務正在執行，cloud 仍會對那筆舊任務發 `depart`，讓它走完原流程。

完整流程：桶達 95% 或使用者呼叫 `POST /collect` → cloud 建立／更新 `queued` task → 車空閒時取最高優先級並送 `left/right` → 車回報 `accepted`、`in_progress` → 車在指定桶對接後於 `smartwaste/tasks/events` 送 `docked`（相同 `task_id`、`target`）→ cloud 對該桶送 `empty` → 桶在 status topic 回報 `dump_result=completed` → cloud 記 `dump_state=completed` 並送 `center` → 車抵達集中地並完成卸載後才送 `completed` → task `status=completed` → 車送新 `idle` 心跳後取下一筆。桶倒桶失敗或逾時仍送既有 `abort` 並標記 task `failed`；失敗需求不自動重派，使用者可重新請求。車端接入前可用 `cloud/simulate_car.py` 的 `idle`、`arrive`、`completed` 事件測試。

`GET /requests` 可查待辦表狀態；`DELETE /requests/{bin_id}` 只接受 `queued`，會把任務標為 `cancelled`。已指派／出發的任務不能透過此 API 取消，也沒有新增取消或回程命令。取消後即使讀值維持 95% 以上也不會立刻重建；先讀到低於 95%，之後再次達 95% 才算新一波。已完成任務同樣依新一波高讀值建立需求，不再使用 80% 門檻。手動 `POST /collect` 可隨時建立新需求。CloudFormation 範本由 `python cloud/build.py` 產生；三個 inline Lambda 的 Python 來源以標準函式庫 zlib/base85 壓縮，原始碼仍是 `cloud/backend.py`。

## 模擬到站與實體垃圾車倒垃圾（2026-12-22）

垃圾車後輪驅動故障，循跡與前輪轉向可獨立短暫展示；實際前往桶邊與集中地由 `SmartWaste_Home/` 網頁模擬及人工搬運。**本輪沒有改 `SmartWaste_Home/` 或 `car/`**。`SmartWaste_Home/server.py` 目前仍使用舊 `collect/depart/completed`，模擬方須依下列介面更新，否則不能跑新版實體倒垃圾流程。使用者的收運請求仍走既有 cloud `POST /collect` 或桶的 95% 自動待辦；網頁不能直接叫桶或車的 servo 開啟。

模擬方使用現有 `car01` 憑證及 MQTT client ID `car01`，訂閱 `smartwaste/car/car01/command`。它負責週期回報 `smartwaste/car/car01/status` 的 `{"device_id":"car01","status":"idle","task_id":null,"timestamp":"<UTC>"}`，以便 cloud 派下一筆任務。收到 `left/right` 後可在網頁演出行程；只有**確實對接到指定桶**，才向 `smartwaste/tasks/events` 發：

```json
{"device_id":"car01","task_id":"<task_id>","target":"bin01","status":"docked","timestamp":"<UTC>"}
```

此事件是「車已到桶、可以開桶」的通知，不是開桶命令。cloud 核對目前 task 與 target，才對 `smartwaste/bins/{bin_id}/command` 發 `empty`；桶端 bridge 控制 Arduino 底板、由超聲波判斷並回報 `dump_result`。模擬方收到 `center` 後演出前往集中地。只有**已抵達集中地**，才向同一事件 topic 發：

```json
{"device_id":"car01","task_id":"<task_id>","target":"bin01","status":"center_arrived","timestamp":"<UTC>"}
```

cloud 只有在該 task 的 `dump_state=completed`、目前車與 task 相符時才允許倒垃圾；接著對 `smartwaste/car/car01/command` 發：

```json
{"command":"unload","task_id":"<task_id>","command_id":"<task_id>","target":"bin01","expires_at":"<UTC + 30 秒>"}
```

**網頁與實體垃圾車 RPi 都訂閱此 command topic**，因此網頁能顯示「雲端已允許倒垃圾」，而 RPi 的獨立 [car_dumper/bridge.py](car_dumper/bridge.py) 才操作收集裝置。RPi 使用獨立的 IoT Thing／憑證／MQTT client ID `car01-dumper`，不與網頁共用 `car01` client ID 或私鑰。實體 Servo 4 原以 90° 開、0° 關完成測試；為避免開啟時碰到相機、讓關閉位置離開 0° 端點，**新設定採用 77° 開、7° 關**。`--close-angle` 可調關閉角度，開啟角度為該值加 `--open-offset`（預設 70°）；使用者已確認新角度在實車關閉到位且開啟不碰相機。RPi 收到有效 `unload` 後固定開啟 3 秒（可調），關閉後在 `smartwaste/car/car01/unload/status` 發：

```json
{"device_id":"car01-dumper","task_id":"<task_id>","command_id":"<task_id>","target":"bin01","result":"completed","timestamp":"<UTC>"}
```

硬體命令失敗時 `result` 改為 `failed` 並附 `reason`。cloud 收到相符結果才將 task 設為 `completed`，再在車端 command topic 發 `{"command":"unload_complete","task_id":"<task_id>","target":"bin01"}`；失敗或逾時 30 秒發 `unload_failed` 與原因，task 設為 `failed`。模擬方只負責顯示結果，**不再自行發 `completed`**；任務結束後送新的 `idle` 心跳以領取下一筆。這一輪沒有替已出發任務新增取消或回程指令。其他現有 `abort` 只用於桶倒垃圾失敗。

與先前版本相比，`docked` 可直接接在 `requested` 後，不必另外發 `accepted/in_progress`；新任務的 requested 等待到站時間改為 10 分鐘，出發命令本身仍須在 30 秒內接收。模擬方須拒絕過期命令，以 `(task_id, command)` 去重；重複送同一筆 `center_arrived` 時 cloud 只重送原 `unload`，實體 RPi 不得重複開 Servo 4。實體端沒有超聲波或關閉感測器，`completed` 僅代表程式已下達關閉命令。實體設定與憑證步驟見 [car_dumper/README.md](car_dumper/README.md)。

**Demo 順序**：重新部署本輪 `cloud/stack.json` → 在垃圾車 RPi 依 `car_dumper/README.md` 建立獨立憑證、先本機測 Servo 4 再啟動 dumper bridge → 啟動 bin01/bin02 原本的 bridge → 啟動更新後的 `SmartWaste_Home` live 模式（或暫用 CloudShell 的 `cloud/simulate_car.py --event idle/docked/center-arrived`）→ 由 `POST /collect` 或桶 95% 建立待辦 → 看 `left/right` → 人工搬到目標桶並送 `docked` → 看桶開關與 `dump_state=completed`、收到 `center` → 人工搬到集中地並送 `center_arrived` → 看網頁收到 `unload`、實體 Servo 4 開 3 秒再關 → 看 `unload_complete` 及 task `status=completed` → 網頁送新 `idle`。循跡短展示可在這段流程前以現有 `car/main.py follow-line` 做，無需讓它承擔雲端訊號。

2026-12-22 實測進度：新版 stack 已部署，`car01-dumper` 獨立憑證已簽發並安裝在 `trashcar@192.168.50.243`；橋接程式使用該憑證成功連上 AWS IoT。CloudShell 測試用 `unload` 命令讓 Servo 4 實際開啟再關閉，bridge 成功發出 `result=completed`。這筆測試沒有真實收運 task，因此尚未驗證整個 task 完成流程。雲端測試用的是舊 90°／0° 角度；其後單機實測確認新預設 77°／7° 適合目前機構。MQTT bridge 已以 `--close-angle 7 --open-offset 70 --open-seconds 3` 重啟並顯示連線成功。
