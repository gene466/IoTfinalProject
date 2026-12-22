# SmartWaste Home ｜ 三層住宅清運車

## 1. 本機互動

打開 web/index.html 即可操作。單檔 SmartWaste_Home.html 內容相同，已內含 Three.js 和地圖。使用支援 WebGL 2 的 Chrome 或 Edge，不用安裝任何套件。它在瀏覽器內即時計算車輛行進，無網路時仍可用，也不會發送硬體訊號。

|想做的事|操作|
|---|---|
|試跑一趟|預設玄關 → 客廳 → 戶外，按「開始清運」。可用 2× 或 4×。|
|任意桶到另一個桶|先選「出發位置」，此時會清空原路線。取消「最後送往戶外大垃圾桶」，再選目標房間並出發。|
|多站收運|在右側分樓層依序點選房間，或直接點地圖標籤。再次選取或按 × 可移除。勾選自動送往戶外會在最後一個房間後接上大桶。|
|途中突然換目標|車子行駛中或暫停時點選另一房間。當下位置與已載垃圾會保留，待辦站點會換成新目標及所選的戶外終點。|
|沿原路退一段|按「退回 1.5 m」。若本段不足 1.5 m，就退到本段起點或最近一次出梯處。退完會停下，點下一個房間即可出發。|
|倒車到別處|按「倒車改道」再點房間標籤、右側房間按鈕或地圖空地。車尾朝行進方向，靠站後轉正。|
|走到任意空地|按「指定位置」後點選可通行地面，抵達後會停在該處。太靠近牆或家具的點會被拒絕。|
|調整視角|拖曳旋轉、右鍵平移、滾輪縮放。左側樓層按鈕固定檢視某一樓，「自動」恢復跟隨切層。外觀模式只看房子外部。|
|重新排練|重設會回到所選出發點，清空里程、貨物和待辦站點。|

建議演示一次 1F 餐廳 → 3F 客房 → 2F 休閒室 → 戶外。升降梯運作中若改道，會先抵達原訂樓層，接著重新選路。移動時綠色線是當下規劃結果，實際導航只讀地圖。車尾的袋子代表有載貨，左下數字為模擬收運次數。戶外卸貨為模擬。

## 2. 地圖與演算法

nav.mjs 同時定義障礙物與場景尺寸。每層 12 × 9.2 公尺，樓高 3.15 公尺。室內區域有 12 個靠站點，另外有玄關及戶外，共 14 個。樓層、家具和車身比例為展示假設。

- 已知靜態地圖。以 20 cm 網格執行八方向 A*，代價為路徑距離，啟發式為到終點的直線距離。障礙物外擴 38 cm，檢查移動線段，再以視線可達性簡化折線。跨層必經升降梯。室外限定走步道。
- 本機模式每次指定目標時從當前位置計算路徑。以不超過 20 ms 的時間步更新朝向、速度和位置。最高速度 1.35 m/s，可原地轉向，模擬掃地機器人的運動方式。沒有使用黑膠帶、相機辨識、SLAM 或動態感測。車子保留原外觀，轉向運動不代表實車的最小迴轉半徑。
- 升降梯、房門通行、垃圾裝載與戶外卸貨都用虛擬狀態表示。出發位置選單用來布置新的排練，行駛中請用改道功能。

## 3. 連線模式

原 App 派車 → Cloud → 本機 car01 → 到站後向 Cloud 發送 docked → 實體桶回報倒完 → Cloud 發送 depart → 車抵達戶外並模擬卸貨 → completed。網站與 Flutter 分開執行。連線頁面不提供本機派車、倒退和改道按鈕，以保持原任務與實體桶一致。

原有後端支援 bin01、bin02，因此先將兩者設為 1F 廚房、1F 餐廳。其他 10 個桶只用於本機排練。若現場要演示跨樓層，可將 server.py 頂部 TARGET 的值由 b1、b2 改成其他靠站 ID 後重啟，不需調整實體桶的 AWS 名稱。每個實體桶只配對一個虛擬位置。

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

3. 下載新產生的 device.crt 到同一個 .smartwaste-car 目錄。腳本只使用 ap-southeast-2 的 smartwaste，若已有 car01 憑證會停止，請先找原持有人確認。註冊中途失敗時，先用輸出的 certificate ID 在 IoT Core 核對綁定及啟用狀態，避免重建。預設 endpoint 取自 main/trashcan/README.md。若與 CloudShell 顯示不同，啟動時加 --endpoint 主機名稱。

## 5. 正式 Demo

1. 確認電腦自動校時、網路允許 TLS 8883。依原本 main/trashcan/README.md 啟動兩台 bridge，bin01 用 --empty 13 --floor 14.9，bin02 用 --empty 12 --floor 16。依現場實際硬體校正。確認 App 顯示桶子在線。
2. 請先關閉使用相同連接埠的其他版本，執行 live.bat 或以下指令。

~~~powershell
.\.venv\Scripts\python.exe server.py --live
~~~

3. 確認打開的是 http://127.0.0.1:8765/ ，右上顯示「AWS IoT 已連線」，側欄顯示「等待 App 派車」。這代表 MQTT 訂閱已成功。等待 App 刷新 car01 的 idle 心跳後，從 App 選一個桶派車。畫面沒有派車按鈕。**只要 live 程式仍在執行，即使關閉頁籤也會處理派車**。停止接單請在任務結束後用 Ctrl+C。
4. 出發時會收到 collect，送 accepted 和 in_progress。畫面停在目標並穩定 0.8 秒後，車端送 docked。Cloud 下達 empty，實體桶完成後回報 dump_result。Cloud 核對後送 depart。車端只接收符合 task_id 及 target 的 depart 才顯示倒桶完成並前往戶外。戶外卸貨後送 completed 和新 idle 心跳。下一筆派車要等 App 更新，車子會從戶外出發。
5. 未收到 depart 時不會自動成功。等候 45 秒、收到 abort、定位失敗或行駛中斷線，車會停住。檢查下方訊號紀錄、終端和 App 的任務狀態。確認底板安全關閉、Cloud 任務已結束，再重新啟動模擬器。連線中斷時 Cloud 可能需要等待既有超時機制清除任務。不要重送 empty 或用舊測試腳本強行完成。

### MQTT 對照

|方向|Topic|內容|
|---|---|---|
|訂閱|smartwaste/car/car01/command|collect、depart、abort|
|發佈|smartwaste/car/car01/status|每 7 秒及狀態轉換時的心跳|
|發佈|smartwaste/tasks/events|accepted、in_progress、docked、completed、failed|

TLS 雙向憑證，client ID car01，QoS 1，retain 關閉。只接受未過期的 collect，執行期間依 task_id 去重。車端不直接控制伺服馬達，也沒有訂閱桶端遙測的權限。等待倒桶代表已發出 docked，無法藉此得知底板的即時角度。MQTT PUBACK 代表 broker 接收，最後任務狀態請以 Cloud 為準。

## 6. 測試及開發

- 本機排練由 app.js 在瀏覽器逐步呼叫 nav.mjs。scene.js 負責 3D 模型和鏡頭。連線模式由 server.py 在收到 collect 後以 Node.js 執行 segment.mjs，同一份導航程式算出去程及戶外運送兩段，依 20 Hz 時間軸執行。確認位置、朝向與停止條件後才允許到站。第二段必須等相同任務和相同桶的 depart。實體端能確認室內底板回報，戶外沒有獨立感測器。
- node test.mjs 可驗證 182 個不同起終點組合與 100 次改道。Python 測試使用原專案的 validation/backend.py 與 validation/dump_cycle.py，透過 moto 和模擬讀值執行，不連真正 AWS。
- 修改 JS 或地圖後，請在資料夾執行 npm install 和 npm run build 更新 web/index.html。正式模式會讀取本機 nav.mjs，修改後必須同步重建畫面。

~~~powershell
node test.mjs
.\.venv\Scripts\python.exe -m pip install "moto[dynamodb]>=5,<6"
.\.venv\Scripts\python.exe -m unittest -v
~~~
