# SmartWaste Home ｜ 三層住宅清運車

## 1. Demo 操作

- 先依 [Cloud 部署說明](../cloud/README.md) 在雪梨區更新現有 smartwaste 堆疊，使用本次的 `cloud/stack.json`。新版支援房間選擇、待辦同步、電量、充電與草坪卸貨紀錄。舊版可能忽略房間並派往預設位置。
- 在 Windows 雙擊 `iot_final_project/run-aws.bat`，或在 iot_final_project 目錄執行下方指令。Chrome 開啟後使用現有 Cognito 帳號登入。換堆疊時依 CloudFormation Outputs 更新 `aws-demo.json` 的 API_URL 與 CLIENT_ID。請勿將密碼或私鑰寫入該檔。直接執行 `flutter run` 仍會進入獨立的離線版。

~~~powershell
flutter run -d chrome --web-port=5050 --dart-define-from-file=aws-demo.json
~~~

- 依第 4、5 節啟動車與桶。App 先選實體桶，再選本趟的樓層房間並確認。每趟前往一間房，再到草坪大桶卸貨。可安排另一桶排隊，只有尚未指派的待辦可取消。滿 95% 的桶會由雲端自動排程，啟動 live.bat 前就應做好接料準備。
- SmartWaste_Home.html 與 web/index.html 是相同的唯讀地圖。直接開檔能預覽地圖，點頁面連結可進入 live.bat 提供的即時畫面。可旋轉、平移、縮放、跟車、切換樓層或外觀。排程隨車輛心跳更新，順序依雲端優先級，離線桶暫時跳過。
- 車端啟動時滿電，每公尺扣 0.4 個百分點。玄關或草坪站待命每秒充 1 個百分點，上限 100%。電量低於 20% 時雲端會保留待辦，等下一次符合門檻的待命心跳。電量不跨程序保存。

## 2. 地圖與演算法

nav.mjs 同時定義障礙物與場景尺寸。每層 12 × 9.2 公尺，樓高 3.15 公尺。室內區域有 12 個靠站點，另外有玄關及戶外，共 14 個。樓層、家具和車身比例為展示假設。

- 已知靜態地圖。以 20 cm 網格執行八方向 A*，代價為路徑距離，啟發式為到終點的直線距離。障礙物外擴 38 cm，檢查移動線段，再以視線可達性簡化折線。跨層必經升降梯。室外限定走步道。
- server.py 用 Node.js 執行 segment.mjs，每 50 ms 一幀。升降梯與車輛運動為模擬。室內倒桶與戶外卸貨由實體裝置回報，啟動前請先依 [卸貨裝置說明](../car_dumper/README.md) 設定 car01-dumper。

## 3. 連線模式

bin01 預設廚房，bin02 預設餐廳。手動派車可把任一桶的本趟靠站位置指定為下列 12 間房之一。自動任務用預設位置。實際打開的是選定的實體桶。

|樓層|靠站 ID 依序排列|
|---|---|
|1F|b1 廚房、b2 餐廳、b3 客廳、b4 書房|
|2F|b5 主臥室、b6 兒童房、b7 休閒室、b8 浴室|
|3F|b9 工作室、b10 客房、b11 健身房、b12 閱讀室|

Windows 安裝 Python 3.12 和 Node.js 20 或更新版，確認 node --version 可執行。當前端已建置好，不須 npm install。首次執行 setup.bat 安裝 paho-mqtt。若先前已設定 car01 且檔案仍在，可直接進入第 5 節。預設只在本機 127.0.0.1:8765 提供服務。

**live.bat 會接收正式任務並可能觸發實體底板。** 確保桶下有接料容器、手和障礙物已移開。模擬車不會實際承接垃圾。關閉網頁後 Python 仍會運作，結束任務後用 Ctrl+C 停止。

## 4. 只需設定一次的車端身分

如果已有 car01 的有效憑證、對應私鑰、Amazon Root CA 1，直接放入下列路徑並跳到第三節。不要用 bin01 或 bin02 的金鑰。不要同時執行另一個 car01、舊的 simulate_car.py 或測試派車程式。

~~~text
%USERPROFILE%\.smartwaste-car\device.crt
%USERPROFILE%\.smartwaste-car\private.key
%USERPROFILE%\.smartwaste-car\AmazonRootCA1.pem
~~~

如果還沒有車端憑證，先確認 AWS 雪梨區現有 smartwaste stack 的 Outputs 有 car01Policy。請由有管理權限的組員做以下步驟。這會新增車端身分，不會重新部署 Cloud。

1. 在 Demo 電腦完成 setup.bat 後，執行下方三行。make_csr.py 從 Amazon Trust Services 下載公開根憑證，在使用者家目錄產生私鑰與公開申請檔。它不覆寫既有金鑰。

~~~powershell
.\.venv\Scripts\python.exe -m pip install cryptography
.\.venv\Scripts\python.exe make_csr.py
explorer.exe "$HOME\.smartwaste-car"
~~~

2. 上傳這個專案的 setup_car.py 和剛剛產生的 **car01.csr** 到 AWS CloudShell 的乾淨目錄。private.key 必須留在 Demo 電腦。登入正確帳戶後在該目錄執行以下指令。

~~~bash
python3 setup_car.py
~~~

3. 下載新產生的 device.crt 到同一個 .smartwaste-car 目錄。腳本只使用 ap-southeast-2 的 smartwaste，若已有 car01 憑證會停止，請先找原持有人確認。註冊中途失敗時，先用輸出的 certificate ID 在 IoT Core 核對綁定及啟用狀態，避免重建。預設 endpoint 取自 trashcan/README.md。若與 CloudShell 顯示不同，啟動時加 --endpoint 主機名稱。

## 5. 正式 Demo

1. 確認電腦自動校時、網路允許 TLS 8883。依原本 trashcan/README.md 啟動兩台 bridge，bin01 用 --empty 13 --floor 14.9，bin02 用 --empty 12 --floor 16。依現場實際硬體校正。確認 App 顯示桶子在線。
2. 請先關閉使用相同連接埠的其他版本，執行 live.bat 或以下指令。

~~~powershell
.\.venv\Scripts\python.exe server.py --live
~~~

3. 確認打開的是 http://127.0.0.1:8765/ ，右上顯示「AWS IoT 已連線」，側欄顯示「等待 App 派車」。這代表 MQTT 訂閱已成功。等待 App 刷新 car01 的 idle 心跳後，從 App 選一個桶派車。畫面沒有派車按鈕。**只要 live 程式仍在執行，即使關閉頁籤也會處理派車**。停止接單請在任務結束後用 Ctrl+C。
4. 出發時會收到 left 或 right，送 accepted 和 in_progress。畫面停在目標並穩定 0.8 秒後，車端送 docked。Cloud 下達 empty，實體桶完成後回報 dump_result。Cloud 核對後送 center。車端只接收符合 task_id 及 target 的 center 才顯示倒桶完成並前往戶外。抵達草坪時送 center_arrived，雲端記錄 unloading_at 和 unloading_location，再發 unload 給實體卸貨裝置。收到同任務的 unload_complete 才回報 idle。收到 unload_failed 或等待 45 秒未收到結果會停車，請核對設備與雲端任務。
5. 未收到 center 時不會自動成功。等候 45 秒、收到 abort、定位失敗或行駛中斷線，車會停住。檢查下方訊號紀錄、終端和 App 的任務狀態。確認底板安全關閉、Cloud 任務已結束，再重新啟動模擬器。連線中斷時 Cloud 可能需要等待既有超時機制清除任務。不要重送 empty 或用舊測試腳本強行完成。

### MQTT 對照

|方向|Topic|內容|
|---|---|---|
|訂閱|smartwaste/car/car01/command|left、right、center、abort、unload、unload_complete、unload_failed、schedule（相容舊 collect、depart）|
|發佈|smartwaste/car/car01/status|每 7 秒及狀態轉換時回報 battery_level 和 charging|
|發佈|smartwaste/tasks/events|accepted、in_progress、docked、center_arrived、failed|

TLS 雙向憑證，client ID car01，QoS 1，retain 關閉。只接受未過期的派車指令，執行期間依 task_id 去重。車端不直接控制伺服馬達，也沒有訂閱桶端遙測的權限。等待倒桶代表已發出 docked，無法藉此得知底板的即時角度。MQTT PUBACK 代表 broker 接收，最後任務狀態請以 Cloud 為準。

## 6. 測試及開發

測試直接使用 ../cloud/backend.py 與 ../trashcan/dump_cycle.py，透過 moto 和模擬讀值執行，無須連線 AWS。修改前端後在 SmartWaste_Home 執行 npm ci 和 npm run build，同步更新兩份 HTML。

~~~powershell
node test.mjs
.\.venv\Scripts\python.exe -m pip install "moto[dynamodb]>=5,<6"
.\.venv\Scripts\python.exe -m unittest -v
~~~
