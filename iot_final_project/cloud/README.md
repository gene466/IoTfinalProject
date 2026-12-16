# 智慧清運 Cloud

目前提供 Python Lambda 程式與本機模擬測試。Flutter 手機 UI 獨立使用模擬資料。尚未建立 AWS 資源。

## 在專案根目錄測試

使用 Python 3.11 以上及 PowerShell。測試以 Moto 模擬 DynamoDB，並攔截 MQTT 發布。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r cloud/requirements-test.txt
$env:AWS_DEFAULT_REGION = "us-east-1"
.\.venv\Scripts\python -m unittest cloud.test_backend -v
```

## AWS 整合

將 backend.py 放在 Lambda 套件根目錄，使用含 boto3 的 Python 3.12 執行環境。建立兩張僅有字串分割鍵的 DynamoDB 表，分別為 SmartWasteDeviceStatus（device_id）和 SmartWasteTasks（task_id）。以 DEVICE_TABLE、TASK_TABLE、BIN_IDS 環境變數覆寫預設值。BIN_IDS 預設為 bin01,bin02。

| Lambda 入口 | 觸發來源 | 設定 |
| --- | --- | --- |
| backend.api_handler | API Gateway HTTP API v2 | 四條路由均使用 Cognito JWT authorizer，IOT_ENDPOINT 設為含 https:// 的 IoT Data endpoint |
| backend.iot_handler | IoT Rules | 依下方 SQL 建立三條規則，限制裝置只能發送自己的 topic，僅 car01 能送任務事件 |
| backend.timeout_handler | EventBridge 排程 | 每分鐘檢查一次逾時任務 |

```sql
SELECT *, topic() AS topic FROM 'smartwaste/bins/+/status'
SELECT *, topic() AS topic FROM 'smartwaste/car/car01/status'
SELECT *, topic() AS topic FROM 'smartwaste/tasks/events'
```

兩表只由 Lambda 更新，保留版本欄位 _v。Lambda 執行角色需有兩表 GetItem、PutItem 及交易所需的 ConditionCheckItem 權限。僅 API 角色需要 iot:Publish 到 smartwaste/car/car01/command。各觸發來源需獲授權呼叫對應 Lambda。

## 介面與預設值

沿用 [架構文件](../ARCHITECTURE.md) 的 JSON 格式。GET /bins、GET /vehicle、GET /tasks/{task_id} 查詢狀態。POST /collect 接收 {"bin_id":"bin01"}。同一次操作重試時沿用 Idempotency-Key 標頭，可查回原任務且不重送指令。首次受理回傳 202，重試查回既有任務回傳 200。503 delivery_uncertain 附 task_id，應查詢該任務。

- 容量達 80% 顯示 full。手動派車允許未滿的桶。電量低於 20% 禁止派車，電量未知時允許要求，由小車確認。超過 30 秒無回報視為離線。
- 設備使用已同步的 UTC 時鐘。小車須依 task_id 去重並拒絕過期指令。任務依 requested、accepted、in_progress、completed 推進，失敗時送 failed。
- 等待確認 30 秒，執行中 10 分鐘無進度則由排程標為 failed。任務結束後須收到更新的 idle 且 task_id 為 null 的回報才能再派車。雲端逾時不代表實體車已停止。
- 此版只做手動派車。實機整合前需確認門檻、電量支援與回報週期。
