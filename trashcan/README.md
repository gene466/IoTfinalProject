# 垃圾桶 RPi 啟動與實測指南

## 每次啟動兩台垃圾桶

兩台都已燒錄 Arduino 程式、建立 Python 虛擬環境並安裝各自的 AWS IoT 憑證；現有雪梨 `smartwaste` cloud 堆疊不需重新部署。**各在一個 SSH 終端執行下列 bridge，並保持終端開啟。**同一台 RPi 不要同時啟動兩個 bridge，因為它們會爭用 `/dev/ttyACM0`。IP 可能隨網路改變。

第一台 **bin01**（`eason@192.168.50.171`，repo 在 `Desktop`）：

```bash
ssh eason@192.168.50.171
cd ~/Desktop/IoTfinalProject
trashcan/.venv/bin/python trashcan/bridge.py \
  --port /dev/ttyACM0 --device bin01 --empty 10 \
  --endpoint a1rn8zirl6fhth-ats.iot.ap-southeast-2.amazonaws.com
```

第二台 **bin02**（`b12901058@192.168.50.123`，repo 在 `Downloads`）：

```bash
ssh b12901058@192.168.50.123
cd ~/Downloads/IoTfinalProject
trashcan/.venv/bin/python trashcan/bridge.py \
  --port /dev/ttyACM0 --device bin02 --empty 11.5 \
  --endpoint a1rn8zirl6fhth-ats.iot.ap-southeast-2.amazonaws.com
```

若已經 SSH 登入對應 RPi，從 `cd` 那行開始即可。啟動後應看到 `MQTT connection: Success`、每秒左右的距離 JSON，以及每約 5 秒一次的 `MQTT queued: smartwaste/bins/bin01/status` 或 `bin02/status`。AWS IoT MQTT test client 可訂閱 `smartwaste/bins/+/status` 同時看兩台。按 `Ctrl+C` 停止 bridge；關閉 SSH 終端也會結束前景執行的 bridge。`--empty` 現在依 `--device` 預設：bin01 為 10 cm，bin02 為 11.5 cm；指令中仍明寫，方便現場核對。`--floor` 已移除。

## 第二台垃圾桶 bin02（2026-12-20）

bin02 使用同一個雪梨 `smartwaste` CloudFormation 堆疊，但必須有自己的 IoT Thing、憑證、政策和 MQTT client ID `bin02`；不可複製 bin01 的私鑰或憑證。第二台 RPi 是 `b12901058@192.168.50.123`，repo 在 `~/Downloads/IoTfinalProject`，Arduino Uno 在 `/dev/ttyACM0`。已建立 `trashcan/.venv`、安裝依賴並在該 RPi 的 `~/.smartwaste/` 產生 `private.key`、`bin02.csr`、`AmazonRootCA1.pem`。私鑰只留在該 RPi；公開 CSR 可上傳 CloudShell。CloudShell 請使用新版 `cloud/setup_bin.py --device bin02 --csr bin02.csr`，取得 `bin02.crt` 後傳到 RPi 的 `~/.smartwaste/device.crt`。詳細步驟見 [Cloud 手冊](../cloud/README.md)。

燒錄同一份 [ultrasonic_bin.ino](arduino/ultrasonic_bin/ultrasonic_bin.ino) 到第二台的 Arduino。2026-12-20 bin02 曾以 `--device bin02 --empty 12 --floor 16`（舊門檻 14 cm）完成倒桶，bin01 曾以 `--empty 13 --floor 14.9` 完成倒桶；這些是舊演算法的歷史紀錄，**不可用於現在的 bridge**。目前空桶校準值由使用者更新為 bin01 10 cm、bin02 11.5 cm。

## 底板倒桶（新版）

Arduino 超聲波接 D7、底板 servo 訊號接 D9，servo 供電與 Arduino 共地。上傳 [ultrasonic_bin.ino](arduino/ultrasonic_bin/ultrasonic_bin.ino) 後，開機預設下 0° 關閉命令；RPi 串口送 `OPEN` 加換行會下 90°、送 `CLOSE` 加換行會下 0°。Arduino 持續輸出超聲波距離 JSON。

RPi 執行 `python bridge.py --port /dev/ttyACM0 --device bin01|bin02 --endpoint HOST`。`--empty` 依裝置預設為 bin01 10 cm、bin02 11.5 cm（底板關、空桶），`--full` 預設 5 cm。收到 cloud 的 MQTT `empty` 指令才開底板；至少等 1 秒後，新的有效超聲波讀值若換算為 `fill_level == 0`，就視為倒空。保持開啟 1 秒後下達 `CLOSE`，並回報 `dump_result=completed`。40 秒內若始終沒有 0%，會下達 `CLOSE` 並回報 `empty_timeout`。沒有 `--floor`，也沒有關閉後的距離複驗；完成代表已下達關閉命令。cloud 等待倒桶回報的期限為 90 秒，須部署同版 `cloud/stack.json`。沒有 `--endpoint` 時只送桶狀態，不會收到倒桶指令。

下方舊範例的 `--empty 35` 是先前的量測示範。日常啟動請使用本頁最上方的 bin01、bin02 指令。

UNO R3 → USB → Raspberry Pi OS → MQTT → AWS → Flutter。以下示範 Windows 電腦與已連網的 RPi，使用已存在的雪梨 smartwaste 堆疊。所有 RPi 指令以同一個普通使用者執行。範例中的 PI_USER、PI_IP 替換成實際值。RPi 上執行 whoami 和 hostname -I 可以確認。使用 scp 前請先在 RPi 啟用 SSH。

## 1. Windows 接線與上傳

切斷電源後，把 Grove Ultrasonic Ranger V2.0 插到 Base Shield 的 D7，或依[原廠接線](https://wiki.seeedstudio.com/Grove-Ultrasonic_Ranger/)將黃線 SIG 接 UNO D7，紅線接 5V，黑線接 GND，白線留空。不要把 Grove V2.0 當 HC-SR04 接兩個訊號腳。

1. 把 UNO 以 USB 資料線接到電腦。在 Arduino IDE 開啟 [ultrasonic_bin.ino](arduino/ultrasonic_bin/ultrasonic_bin.ino)，選 Arduino Uno 和對應 COM，按上傳。無須額外函式庫。
2. 序列監控視窗選 115200，會看到 {"distance_cm":35.0} 之類的資料。用紙板靠近，距離應變小。no_echo 表示未取得有效回波，請檢查 D7、接線和反射面。
3. 把感測器固定在桶口中央，垂直朝下，避開桶壁。記下空桶距離 E，後續將範例 35 換成 E。預設距離 5 cm 視為滿桶，可用 --full 更改。公式為 round(100 × (E − 距離) / (E − 5))，限制在 0～100%。只估算堆積高度。
4. 關閉序列監控，將 UNO 的 USB 線改插 RPi，RPi 使用自己的電源。

## 2. 先在 RPi 看百分比

Windows PowerShell 在 Git 根目錄執行，傳送程式到 RPi。

```powershell
Set-Location "$HOME\Desktop\IoTfinalProject"
scp -r .\trashcan PI_USER@PI_IP:~/
```

在 RPi 終端執行以下指令。若序列埠不同，把兩次執行 bridge.py 的 --port 都換成實際裝置。

```bash
cd ~/trashcan
sudo apt update
sudo apt install -y python3-venv openssl curl
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m serial.tools.list_ports -v
.venv/bin/python bridge.py --port /dev/ttyACM0 --empty 35
```

確認 fill_level 會跟著紙板移動改變，按 Ctrl+C 停止。若遇到 Permission denied，確認序列埠屬於 dialout 群組後執行 sudo usermod -aG dialout "$USER"，登出再登入。確認 RPi 日期時間正確，否則 TLS 或 AWS 時間判斷可能失敗。

## 3. RPi 產生裝置憑證申請檔

僅首次設定執行。已有 bin01 憑證時直接使用相配的 private.key 和 device.crt，跳過新申請。私鑰留在 RPi，不能上傳 Git 或 CloudShell。

```bash
mkdir -p ~/.smartwaste
cd ~/.smartwaste
umask 077
curl -fsSLo AmazonRootCA1.pem https://www.amazontrust.com/repository/AmazonRootCA1.pem
if [ ! -e private.key ]; then openssl genrsa -out private.key 2048; fi
openssl req -new -key private.key -subj "/CN=bin01" -out bin01.csr
```

在 Windows PowerShell 的專案根目錄執行，將公開申請檔暫存到下載資料夾。

```powershell
scp PI_USER@PI_IP:~/.smartwaste/bin01.csr "$HOME\Downloads\bin01.csr"
```

## 4. 更新 AWS 和建立登入

開啟雪梨 ap-southeast-2 的 CloudShell。為避免上次同名檔造成混淆，先在 Windows 將最新範本複製到下載資料夾，改用新的檔名。

```powershell
Copy-Item .\cloud\stack.json "$HOME\Downloads\grove-stack.json"
```

CloudShell 的「動作 → 上傳檔案」依序上傳 grove-stack.json、bin01.csr 和專案內 cloud/setup_bin.py。確認 CloudShell 使用同一個 AWS 帳號與區域。

```bash
cd ~
aws cloudformation describe-stacks --stack-name smartwaste --query 'Stacks[0].StackStatus'
aws cloudformation deploy --stack-name smartwaste --template-file grove-stack.json --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset
```

只更新現有堆疊，沿用上次 IotHost。若查不到堆疊或更新失敗請先檢查帳號及區域。成功後執行下列指令。

```bash
python3 setup_bin.py --csr bin01.csr --user monitor01
```

此程式建立或重用 bin01 Thing，將申請檔簽成裝置憑證、附加 bin01Policy 並啟用。依畫面輸入兩次新的 App 密碼，至少 12 字元並含大小寫、數字和符號，輸入時不顯示。monitor01 是此專案 Cognito 使用者，目前有呼叫派車 API 的權限，請勿共用。實測頁本身只查詢資料。

- 若已有可用裝置憑證，只建立帳號可用 python3 setup_bin.py --user monitor01。
- 若只有帳號已建立，執行 python3 setup_bin.py --csr bin01.csr。
- 之後只要取得主機名稱和 Flutter 指令，執行 python3 setup_bin.py 即可。無須重建憑證。
- 若建立憑證途中失敗，先檢查 AWS IoT Core 中的憑證狀態、Thing 和政策關聯，勿任意重建或覆蓋現有金鑰。

## 5. RPi 上傳

CloudShell 選「動作 → 下載檔案」，輸入上一步印出的 device.crt 完整路徑，存到電腦下載資料夾。回到 Windows PowerShell。

```powershell
scp "$HOME\Downloads\device.crt" PI_USER@PI_IP:~/.smartwaste/device.crt
```

回到 RPi，把下方 HOST 換成 CloudShell 顯示的 RPi endpoint，只填主機名稱，不含 https://。將 35 換成你的空桶距離。

```bash
cd ~/trashcan
.venv/bin/python bridge.py --port /dev/ttyACM0 --empty 35 --endpoint HOST
```

看到 MQTT connection: Success 後保持程式執行。每 5 秒傳一筆到 smartwaste/bins/bin01/status。MQTT queued 只代表送進發送佇列。可到 AWS IoT Core 的 MQTT 測試用戶端訂閱此 topic，確認收到新資料。停止程式或關閉該終端會停止上傳。

## 6. 電腦上看 Flutter App

Windows PowerShell 執行以下指令。

```powershell
Set-Location "$HOME\Desktop\IoTfinalProject\iot_final_project"
flutter pub get
```

再貼上 setup_bin.py 印出的整行 flutter run 指令，保留 --web-port=5050。用 monitor01 和剛才的密碼登入。Chrome 可按 F12 再按 Ctrl+Shift+M 進入手機預覽。若只跑 flutter run -d chrome 仍會進入模擬模式。

實測頁每 5 秒查 GET /bins。將紙板靠近感測器後等約 5～10 秒，確認 bin01 的距離減少、整數百分比上升，且更新時間有變。停止回報超過 30 秒後顯示離線，保留最後一次數值。若一直顯示舊的 85% 且無距離，可能是上次 smoke.py 的測試資料，檢查上傳紀錄及堆疊更新。
