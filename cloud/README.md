# 智慧清運 Cloud

## 實體垃圾車倒垃圾與網頁模擬方（2026-12-22）

新版 cloud 接受網頁模擬方以 `car01` 身分在 `smartwaste/tasks/events` 發的兩個到站事件：桶邊對接完成送 `docked`，中央集中地到達送 `center_arrived`。前者會讓 cloud 對指定桶發 `empty`；桶回報 `dump_result=completed` 後，cloud 對車端 command topic 發 `center`。後者只有在桶確實完成時才會獲准，cloud 發 `unload` 到 `smartwaste/car/car01/command`，由網頁及獨立的實體垃圾車 RPi 同時訂閱。實體 RPi 的 [car_dumper/bridge.py](../car_dumper/bridge.py) 固定時間控制 Servo 4 開 77°、關 7°，並在 `smartwaste/car/car01/unload/status` 回報 `result=completed/failed`。cloud 收到完成結果才把 task 標為 `completed`，並在 car command topic 發 `unload_complete` 讓網頁顯示結果。網頁模擬方不再自行發 `completed`；最後只需送新的 `idle` 心跳以接下一筆任務。實體端沒有超聲波，完成只代表已下達關閉命令。完整訊息格式在 [HANDOFF.md](../HANDOFF.md)。

獨立垃圾車 RPi 憑證的設定見 [car_dumper/README.md](../car_dumper/README.md)。

## 優先級待辦與派車（SmartWaste Home）

bin01（左桶）或 bin02（右桶）回報 `fill_level >= 95` 時，cloud 為該桶建立一筆持久化待辦；後續讀值更新其優先級，不會因心跳重複建立任務。自動優先級預設為 `100 × 2^((fill_level - 95) / 5)`，95% 是 100 分、100% 是 200 分。`POST /collect` 也進入同一個待辦表，手動優先級預設 150 分；可用 CloudFormation 的 `ManualPriority`、`PriorityDoubling` 參數調整。兩種來源若指向同一個尚未執行的桶，會合併為一筆任務，取較高優先級。

需求加入、車回報新的 `idle`，或每分鐘排程檢查時，cloud 會選最高優先級且桶在線的待辦，原子地指派給在線、空閒的 `car01`。同分時先建立者優先。車忙或離線時待辦保留；目前只有一台車，尚無另一台車可轉派。排程資料存在 DynamoDB `Requests` 表，目前只有兩個桶，排程時讀取表中紀錄並排序。`GET /requests` 可查看待辦狀態；`DELETE /requests/{bin_id}` 只可取消 `queued`，已指派的任務不能取消。取消後同一波高讀值不會立即重建需求，須先讀到低於 95%，之後再升到 95% 才會建立新需求。失敗任務不自動重派，可由使用者重新提出收運請求。

派車時在 `smartwaste/car/car01/command` 對 bin01 發 `left`、對 bin02 發 `right`，不分自動或手動來源。模擬方回報 `docked` 後沿用現有倒桶流程；桶回報完成時，cloud 發 `center`。模擬方回報 `center_arrived` 後，cloud 才發 `unload`；實體收集裝置回報結果後，cloud 完成 task。網頁以 `(task_id, command)` 或任務階段去重。部署時若有舊版手動任務正在執行，該筆舊任務仍會收到 `depart`。完整訊息格式見 [HANDOFF.md](../HANDOFF.md)。這一輪沒有改 `car/`。

## 為第二台垃圾桶 bin02 配置 IoT 憑證

bin02 與 bin01 共用現有雪梨區域的 `smartwaste` 堆疊；堆疊已含 bin02 的 topic、IoT policy 與狀態欄位，**無須再建立或部署另一個 stack**。在第二台 RPi 產生私鑰與 `bin02.csr`，只把公開 CSR 上傳到 CloudShell。CloudShell 也上傳最新版 [setup_bin.py](setup_bin.py)，執行：

```bash
export AWS_DEFAULT_REGION=ap-southeast-2
aws cloudformation describe-stacks --stack-name smartwaste --query 'Stacks[0].StackStatus' --output text
python3 setup_bin.py --device bin02 --csr bin02.csr
```

腳本只針對 bin02 Thing 建立憑證、附加堆疊的 bin02Policy 並啟用；如果 bin02 已附憑證則會停止，以免重複申請。下載 CloudShell 產生的 `bin02.crt`，傳到第二台 RPi 的 `~/.smartwaste/device.crt`，私鑰則保留在該 RPi 的 `~/.smartwaste/private.key`。第二台 bridge 要用 `--device bin02`；Arduino 使用同一份 D7 超聲波、D9 servo 程式。2026-12-20 曾以 `--empty 12 --floor 16` 成功完成 bin02 倒桶任務；那是舊版參數。現行 bridge 已移除 `--floor`，bin02 預設空桶距離為 11.5 cm。`monitor01` 是同一套 Cognito 帳號，不必為 bin02 再建立一個。

## 對接後倒桶流程（2026-12-19）

現有 `POST /collect` 是使用者的高階收運請求，不提供直接開底板的 HTTP API。請求現在可能先回傳 `queued`，待車空閒才派發。模擬方在 `smartwaste/tasks/events` 回報 `docked`，cloud 核對 `task_id` 與 `target` 後向 `smartwaste/bins/{bin_id}/command` 發 `empty`。垃圾桶在既有 status topic 回報 `dump_result=completed` 或 `failed`（失敗附 `reason`）。完成後 cloud 向車端 command topic 發 `center`，失敗時發 `abort`。桶端開啟後等待 `fill_level == 0`，最多 40 秒，再保持開啟 1 秒並關閉；cloud 等待桶回報的期限已延長為 90 秒，須部署新版 stack；排程每分鐘檢查一次。到集中地後仍須等實體 Servo 4 倒垃圾結果，完整訊息格式見根目錄 [HANDOFF.md](../HANDOFF.md)。

這一輪沒有修改 `car/`。CloudShell 上傳新版 `stack.json` 與 [simulate_car.py](simulate_car.py)，部署堆疊後，先執行 `python3 simulate_car.py --bin-id bin01 --event idle` 模擬車端在線，再透過已驗證的 Cognito 帳號呼叫 `POST /collect` 建立任務，取得 `task_id`。測試腳本請勿與 SmartWaste Home 同時使用。執行 `python3 simulate_car.py --task-id TASK_ID --bin-id bin01 --event docked` 模擬對接；垃圾桶完成後，執行 `python3 simulate_car.py --task-id TASK_ID --bin-id bin01 --event center-arrived`。實體垃圾車 RPi 的 `car_dumper/bridge.py` 在收到 `unload` 後控制 Servo 4 並回報結果，cloud 才結束任務。桶端需先啟動 `bridge.py --endpoint HOST`。

本目錄獨立於 Flutter。所有指令在專案根目錄 IoTfinalProject 執行，AWS 操作則在 CloudShell 執行。Flutter 連線與車端設定見 [SmartWaste Home](../SmartWaste_Home/README.md)。POST /collect 可額外指定 room（b1 至 b12）。車端心跳帶 viewer=home 時，後端回傳 schedule。抵達草坪的 center_arrived 事件帶 location=out、原 target 和 task_id，雲端核對室內倒桶完成後記錄時間。

## 第一次部署到 AWS

1. 在 AWS Console 選擇課程允許且支援本專案服務的區域，整組使用同一區域。確認帳號可建立 IAM 角色、Lambda、IoT Core、DynamoDB、Cognito、HTTP API、CloudWatch Logs 與 EventBridge。若課程帳號禁止建立角色，先確認可用的既有角色。資源可能計費，請先設定預算提醒。
2. 開啟 AWS CloudShell，從 Actions → Upload file 分別上傳本機 cloud/stack.json 和 cloud/smoke.py。不要上傳憑證。以下指令取得該區域的 IoT 主機並建立或更新 smartwaste 堆疊。每個帳號和區域只部署一份，避免多組規則監聽相同 topic。

```bash
HOST=$(aws iot describe-endpoint --endpoint-type iot:Data-ATS --query endpointAddress --output text)
aws cloudformation deploy --stack-name smartwaste --template-file stack.json --parameter-overrides IotHost="$HOST" --capabilities CAPABILITY_IAM
aws cloudformation describe-stacks --stack-name smartwaste --query 'Stacks[0].Outputs' --output table
```

3. 部署成功後，在尚未接上設備的測試環境執行以下指令。測試先確認未授權請求回傳 401，建立臨時 Cognito 使用者、登入、查詢小車，並透過 MQTT 寫入一筆 bin01 的 85% 模擬資料。成功時可看到兩行 PASS。測試不會呼叫派車 API，結束時會嘗試刪除臨時帳號。模擬資料會留在資料表，直到下次設備回報覆寫。若中斷請檢查 Cognito 是否有殘留的 check- 帳號。

```bash
python3 smoke.py
```

4. 實機串接時，在 AWS IoT Core 為 bin01、bin02、car01 建立各自的 Thing 和啟用的 X.509 憑證。為各憑證附加堆疊 Outputs 中同名的 bin01Policy、bin02Policy、car01Policy。將 IoT 主機、對應憑證、私鑰和 Amazon Root CA 1 安全交給各設備負責人，Client ID 使用對應名稱。私鑰僅存放於相應設備的安全位置，不要提交 Git 或傳到聊天。
5. 之後 App 串接需要 Outputs 的 ApiUrl、UserPoolId、ClientId 及區域。此使用者集區僅允許管理者建立使用者。測試登入時用 Cognito 建立專用帳號，API 使用 Authorization Bearer JWT。已允許 http://localhost:5050 和 http://127.0.0.1:5050 的 GET 查詢。Grove 實測流程請看 [垃圾桶操作手冊](../trashcan/README.md)。

如部署失敗，查看 CloudFormation → smartwaste → Events 的第一筆 CREATE_FAILED 或 UPDATE_FAILED 原因。移除堆疊前，先從憑證卸下堆疊建立的 IoT 政策。兩張資料表採 Retain，刪除堆疊會保留資料表並可能持續計費。

## 本機測試與更新

Python 3.11 以上，PowerShell。build.py 只使用標準函式庫，將 backend.py 內嵌到三個 Lambda。每次修改後重新產生 stack.json，再上傳並重跑部署指令。不要手改產物。

```powershell
python -m venv cloud/.venv
cloud/.venv/Scripts/python -m pip install -r cloud/requirements-test.txt
$env:AWS_DEFAULT_REGION = "us-east-1"
python cloud/build.py
cloud/.venv/Scripts/python -m unittest discover -s cloud -v
cloud/.venv/Scripts/cfn-lint.exe cloud/stack.json
```

## 與 Edge 的約定

沿用[架構文件](../iot_final_project/ARCHITECTURE.md)的 JSON，設備時間使用同步的 UTC。預設小車 car01、垃圾桶 bin01 和 bin02。建議每 5 至 10 秒回報，超過 30 秒視為離線。

| MQTT topic | 用途 |
| --- | --- |
| smartwaste/bins/{bin_id}/status | 垃圾桶回報容量，80% 起標示 full |
| smartwaste/car/car01/status | 小車回報 status、task_id、location 和 battery_level。無電量感測時可傳 null |
| smartwaste/car/car01/command | 小車訂閱指令，以 `(task_id, command)`／任務階段去重且拒絕過期指令 |
| smartwaste/tasks/events | 小車回報 accepted、in_progress、docked、center_arrived 或 failed |

GET /bins、GET /vehicle、GET /requests 和 GET /tasks/{task_id} 查詢狀態。POST /collect 接收 {"bin_id":"bin01"}。首次受理回傳 202，狀態可能是 `queued` 或 `requested`；重試同一次請求務必沿用 Idempotency-Key，命中既有任務時回傳 200。DELETE /requests/{bin_id} 只可取消 `queued`，取消後任務狀態為 `cancelled`。503 delivery_uncertain 附 task_id，應查詢任務。

手動待辦允許未滿的桶。電量低於 20% 時保留待辦、不派車；電量未知時允許派發。出發命令 30 秒內有效；已派任務等待桶邊到站最多 10 分鐘，桶倒垃圾回報最多 45 秒，集中地卸貨回報最多 30 秒，逾時由每分鐘排程標為 failed。任務結束後須收到更新的 idle 且 task_id 為 null 的回報才能再派車。雲端逾時不代表實體裝置已停止。
