# IoT 智慧垃圾桶與自主垃圾運輸系統 — System Architecture

## 1. Project Overview

本專題建立一套智慧垃圾桶與自主垃圾運輸系統。垃圾桶透過感測器取得滿溢程度，小車負責自主導航與垃圾清運，AWS Cloud 負責設備通訊、資料儲存及清運任務管理，Flutter App 則提供使用者遠端監控與手動派車的介面。

App 的三項主要功能：

1. 查看每個垃圾桶的滿溢程度。
2. 查看小車的電量、連線狀態及目前任務等基本資訊。
3. 手動要求小車前往指定垃圾桶進行清運。

系統採用 Edge Computing 與 Cloud Computing 的混合架構。即時硬體控制與影像辨識在 Raspberry Pi 執行，跨設備的任務判斷及資料管理在 AWS 執行。App 不負責自主導航或清運決策。

## 2. Overall Architecture

```mermaid
flowchart TB
    APP[Flutter App]

    subgraph AWS[AWS Cloud]
        AUTH[Amazon Cognito]
        API[API Gateway]
        LAMBDA[AWS Lambda]
        DB[(DynamoDB)]
        IOT[AWS IoT Core]
        RULES[IoT Rules Engine]

        AUTH -.->|JWT 驗證| API
        API <-->|API Request / Response| LAMBDA
        LAMBDA <-->|讀寫狀態與任務| DB
        LAMBDA -->|Publish Command| IOT
        IOT --> RULES
        RULES -->|儲存感測與狀態資料| DB
        RULES -->|觸發任務判斷與事件處理| LAMBDA
    end

    APP -.->|登入取得 Token| AUTH
    APP <-->|HTTPS REST API| API
    BIN1[智慧垃圾桶 A / Raspberry Pi]
    BIN2[智慧垃圾桶 B / Raspberry Pi]
    CAR[自主清運小車 / Raspberry Pi + Camera]
    STATION[垃圾集中站]

    BIN1 <-->|MQTT over TLS| IOT
    BIN2 <-->|MQTT over TLS| IOT
    CAR <-->|MQTT over TLS| IOT
    CAR -.->|實體運輸與卸載| STATION
```

- **App ↔ Cloud：** HTTPS REST API，使用 JSON 交換資料。
- **Edge Device ↔ Cloud：** MQTT over TLS，透過 AWS IoT Core 傳送感測資料、裝置狀態及清運指令。
- **Edge Device ↔ Hardware：** 由 Raspberry Pi 控制感測器、Camera、馬達及卸載機構。

App 不需要知道 Raspberry Pi 的 IP Address，也不需要與設備位於同一個 Wi-Fi 網路，但遠端操作時雙方皆須能連線至 AWS。

## 3. Responsibilities

### 3.1 App — Flutter / Dart

App 作為使用者介面，負責以下功能：

| 功能 | 說明 |
| --- | --- |
| 垃圾桶監控 | 顯示每個垃圾桶的 ID、容量百分比、連線狀態、是否需要清運及最後更新時間。 |
| 小車監控 | 顯示電量（硬體支援時）、連線狀態、目前位置或站點（若可取得）、執行狀態及任務目標。 |
| 手動派車 | 選擇垃圾桶，透過 HTTPS API 提出清運要求。 |
| 任務回饋 | 顯示要求已受理、小車已接收、執行中、完成、失敗等狀態。 |
| 資料更新 | 定期呼叫 API 更新畫面，並處理載入、錯誤、逾時及過期資料。 |
| 使用者驗證 | 取得登入 Token，呼叫受保護的 API。 |

第一版建議採用兩個頁面：

- **Bins Page：** 顯示垃圾桶容量，並提供各垃圾桶的手動清運按鈕。
- **Vehicle Page：** 顯示小車電量、目前狀態及任務資訊。

App 不直接控制馬達、Servo 或 Camera，不直接連接 DynamoDB，也不持有 AWS 裝置私鑰或 IAM Access Key。清運按鈕可以根據畫面資訊停用，但是否真正允許派車須由 Cloud 與小車確認。

### 3.2 Cloud — AWS / Python

Cloud 是系統的 Backend，負責設備通訊、資料管理以及跨設備的清運任務調度。

| AWS 服務 | 負責功能 |
| --- | --- |
| AWS IoT Core | 作為 MQTT Broker，接收垃圾桶與小車的訊息，並將指令傳送給對應設備。 |
| IoT Rules Engine | 根據 MQTT Topic 將資料路由至 DynamoDB，或觸發 Lambda 處理事件。 |
| DynamoDB | 儲存垃圾桶、小車的最新狀態與清運任務資料。 |
| AWS Lambda | 執行 Python Backend 邏輯，包括 API 處理、派車判斷、任務管理與 MQTT 指令發布。 |
| API Gateway | 提供 Flutter App 使用的 HTTPS REST API，將請求交給 Lambda。 |
| IAM / IoT Policy | 管理 AWS 服務及設備的存取權限。 |
| Amazon Cognito | 建議用於 App 登入及 API JWT 授權，避免未授權使用者控制小車。 |

Cloud 的主要運算與決策：

- 判斷哪些垃圾桶達到清運門檻。
- 多個垃圾桶同時需要清運時，選擇優先目標。
- 檢查小車是否在線、待命以及電量是否充足。
- 處理手動與自動清運要求，避免同一台小車同時收到多個有效任務。
- 建立唯一 `task_id`，追蹤任務生命週期及小車回報結果。
- 透過 AWS IoT Core 發布清運指令。

自動清運屬於完整自主系統的建議功能，不是第一版 App 三項功能的必要前置條件。可先完成手動派車，再加入自動調度。

Lambda 是事件驅動的運算服務，沒有必要另外部署一台持續執行的 EC2 Server。IoT Core、Rules、DynamoDB、API Gateway 等資源初期可透過 AWS Console 建立，Python 邏輯則在本地 `cloud/` 開發並部署至 Lambda。

### 3.3 Edge — Raspberry Pi / Python

Edge 負責直接接觸實體設備的工作，確保即時性及硬體安全。

#### 智慧垃圾桶

- 讀取超音波等已配置感測器的數值。
- 根據垃圾桶空桶與滿桶的校正距離，計算滿溢程度。
- 定期透過 MQTT 上傳容量、感測值及設備狀態。
- 若具有卸載機構，處理本地機構控制與小車停靠確認。

容量可先採用以下高度比例估計：

```text
fill_level = clamp((empty_distance - measured_distance)
                   / (empty_distance - full_distance) * 100, 0, 100)
```

其中 `empty_distance` 及 `full_distance` 需依實際垃圾桶校正。此數值是依高度估計的滿溢程度，不代表精確垃圾體積。

#### 自主清運小車

- 使用 Camera 進行循跡、站點辨識及自主導航。
- 控制馬達、Servo 及清運機構；沿用老師提供的 `IoTSimpleCar` 底層控制程式。
- 透過 MQTT Subscribe 接收清運指令，並確認任務可安全執行。
- 前往指定垃圾桶、承接垃圾、運送至集中站及返回待命位置。
- 透過 MQTT 回報小車狀態、任務進度、電量等可取得資訊。
- 根據 `task_id` 防止重複執行任務，並處理過期指令及斷線等異常。
- 本地處理安全停止、避障及機構互鎖；不可依賴雲端即時控制馬達或作為唯一緊急停止機制。

Raspberry Pi 不一定能直接取得外部電池的剩餘百分比，須先確認老師提供的小車是否具備電池監測模組。若不具備，需另行評估 ADC、電壓感測或電量計；第一版可將電量標示為未知，不應以假資料冒充實際量測結果。

### 3.4 Computing Allocation

| 工作 | App | Cloud | Edge |
| --- | :---: | :---: | :---: |
| UI 與使用者操作 | ✓ | | |
| 讀取感測器及計算滿溢程度 | | | ✓ |
| 電量量測及換算 | | | ✓ |
| Camera 影像辨識、循跡與馬達控制 | | | ✓ |
| 儲存與整合各設備資料 | | ✓ | |
| 全域清運需求判斷與優先排序 | | ✓ | |
| 建立及派遣清運任務 | | ✓ | |
| 執行任務與本地安全確認 | | | ✓ |
| 任務狀態回報與顯示 | 顯示 | 管理 | 回報 |

## 4. Communication Protocol

### 4.1 REST API — App ↔ Cloud

以下為建議的第一版 API 介面，由 API Gateway 對外提供，AWS Lambda 執行實際邏輯。

| Method | Endpoint | 說明 |
| --- | --- | --- |
| GET | `/bins` | 取得所有垃圾桶的最新狀態。 |
| GET | `/vehicle` | 取得小車的最新狀態與目前任務。 |
| POST | `/collect` | 要求小車清運指定垃圾桶。 |
| GET | `/tasks/{task_id}` | 查詢清運任務狀態。 |

#### GET /bins — Response Example

```json
{
  "bins": [
    {
      "device_id": "bin01",
      "fill_level": 85,
      "status": "full",
      "online": true,
      "updated_at": "2026-12-15T15:00:00Z"
    },
    {
      "device_id": "bin02",
      "fill_level": 32,
      "status": "normal",
      "online": true,
      "updated_at": "2026-12-15T15:00:00Z"
    }
  ]
}
```

#### GET /vehicle — Response Example

```json
{
  "device_id": "car01",
  "battery_level": 76,
  "status": "idle",
  "online": true,
  "location": "station",
  "task_id": null,
  "target": null,
  "updated_at": "2026-12-15T15:00:00Z"
}
```

#### POST /collect — Request Example

```json
{
  "bin_id": "bin01"
}
```

成功受理時回傳 HTTP `202 Accepted`：

```json
{
  "task_id": "task-001",
  "target": "bin01",
  "status": "requested"
}
```

`requested` 只代表 Cloud 已受理任務，並不代表小車已收到或開始移動。App 可透過任務查詢 API 取得後續狀態。若小車忙碌、離線或電量不足，API 應拒絕派車並回傳明確原因。建議使用 HTTPS、JWT 授權，以及請求去重機制。

### 4.2 MQTT — Edge ↔ Cloud

| MQTT Topic | Publisher | Subscriber / Consumer | 說明 |
| --- | --- | --- | --- |
| `smartwaste/bins/{bin_id}/status` | 垃圾桶 | Cloud | 上傳垃圾桶容量與狀態。 |
| `smartwaste/car/car01/status` | 小車 | Cloud | 上傳小車基本資訊。 |
| `smartwaste/car/car01/command` | Cloud | 小車 | 傳送清運指令。 |
| `smartwaste/tasks/events` | 小車 | Cloud | 回報任務進度或執行結果。 |
| `smartwaste/bins/{bin_id}/command` | Cloud（若需要） | 垃圾桶 | 選用：垃圾桶機構協調指令。 |

垃圾桶上傳資料範例：

```json
{
  "device_id": "bin01",
  "fill_level": 85,
  "distance_cm": 4.5,
  "timestamp": "2026-12-15T15:00:00Z"
}
```

小車上傳資料範例：

```json
{
  "device_id": "car01",
  "battery_level": 76,
  "status": "idle",
  "location": "station",
  "task_id": null,
  "timestamp": "2026-12-15T15:00:00Z"
}
```

Cloud 傳送清運指令範例：

```json
{
  "command": "collect",
  "task_id": "task-001",
  "target": "bin01",
  "expires_at": "2026-12-15T15:00:30Z"
}
```

小車回報任務事件範例：

```json
{
  "device_id": "car01",
  "task_id": "task-001",
  "status": "accepted",
  "timestamp": "2026-12-15T15:00:05Z"
}
```

各 Raspberry Pi 使用獨立 Client ID、X.509 憑證及 Private Key，並設定最小必要 IoT Policy。控制指令建議使用 QoS 1、`retain=false`，小車必須依任務 ID 去重並檢查有效期限。所有範例數值與時間僅用於說明資料格式。

## 5. Data Storage — DynamoDB

第一版僅需要兩張主要資料表：

| Table | Partition Key | 用途 |
| --- | --- | --- |
| `SmartWasteDeviceStatus` | `device_id` (String) | 每個垃圾桶與小車的最新資料。 |
| `SmartWasteTasks` | `task_id` (String) | 清運要求、目標及任務狀態。 |

如需歷史感測資料或圖表，再加入 `SmartWasteSensorHistory`，以 `device_id` 作為 Partition Key、`timestamp`（例如 epoch milliseconds）作為 Sort Key。

IoT Rules 的 SQL 範例：

```sql
SELECT * FROM 'smartwaste/bins/+/status'
```

```sql
SELECT * FROM 'smartwaste/car/+/status'
```

Rules 可使用 DynamoDBv2 Action 將資料寫入資料表，或將 MQTT 事件交給 Lambda，由 Lambda 驗證並更新資料。若同一則訊息需要先更新資料再進行派車判斷，建議在同一個處理流程中依序完成，避免獨立 Rule Actions 的非同步執行順序造成舊資料判斷。最新狀態及任務更新也應避免較舊或重複事件覆蓋新狀態。

## 6. Main Workflows

### 6.1 查看垃圾桶及小車狀態

```mermaid
sequenceDiagram
    participant E as Raspberry Pi
    participant I as AWS IoT Core
    participant R as IoT Rules
    participant D as DynamoDB
    participant L as Lambda
    participant G as API Gateway
    participant A as Flutter App

    E->>I: Publish 裝置狀態
    I->>R: Route MQTT Message
    R->>D: 更新裝置資訊
    A->>G: GET /bins 或 GET /vehicle
    G->>L: Invoke
    L->>D: 查詢最新資料
    D-->>L: 裝置資料
    L-->>G: JSON Response
    G-->>A: HTTP Response
    Note over A: 更新畫面及最後更新時間
```

第一版可每 3–5 秒呼叫 API 更新畫面，並根據最後一次狀態回報時間判斷設備是否離線。無須先導入 WebSocket 或 SSE。

### 6.2 手動清運

```mermaid
sequenceDiagram
    participant A as Flutter App
    participant G as API Gateway
    participant L as Lambda
    participant D as DynamoDB
    participant I as AWS IoT Core
    participant C as Raspberry Pi 小車

    A->>G: POST /collect
    G->>L: 驗證後轉交請求
    L->>D: 檢查狀態並原子性保留任務
    alt 可派車
        L->>I: Publish collect command
        L-->>G: 202 Accepted
        G-->>A: task_id / requested
        I->>C: 清運指令
        C->>C: 本地安全確認與任務去重
        C->>I: Publish accepted 或 failed
        I->>L: IoT Rule 觸發事件處理
        L->>D: 更新任務狀態
        Note over C: 自主導航、清運及回報進度
        A->>G: GET /tasks/{task_id}
        G->>L: Invoke
        L->>D: 查詢任務
        L-->>G: 任務狀態
        G-->>A: JSON Response
    else 不可派車
        L-->>G: 錯誤原因
        G-->>A: 拒絕清運要求
    end
```

Cloud 應處理 MQTT 發布失敗、未收到小車確認及任務逾時等狀況，並釋放或安全恢復已保留的任務。不能因 API 已成功回應，就視為清運已完成。

### 6.3 自動清運（後續功能）

```mermaid
flowchart TD
    A[垃圾桶或小車上傳狀態] --> B[AWS IoT Core / IoT Rule]
    B --> C[Lambda 更新狀態並檢查清運條件]
    C --> D{小車在線、待命且電量足夠?}
    D -->|否| E[不派車]
    D -->|是| F{有垃圾桶達到清運門檻?}
    F -->|否| E
    F -->|是| G[選擇優先清運目標]
    G --> H[原子性建立及保留任務]
    H --> I[MQTT 發布清運指令]
    I --> J[小車自主執行並回報]
```

初步可設計容量達 80% 需要清運、電量低於 20% 不派車、多個垃圾桶達標時優先處理最滿的垃圾桶。這些門檻與排序規則為建議值，須依硬體實測與專題需求調整。自動與手動派車須共用同一個任務管理邏輯。

## 7. Project Structure

建議使用單一 Git Repository，將 App、Cloud 與 Edge 分開管理：

```text
smart-waste-iot/
├── app/                         # Flutter App (Dart)
│   ├── lib/
│   │   ├── main.dart
│   │   ├── models/
│   │   │   ├── trash_bin.dart
│   │   │   ├── vehicle.dart
│   │   │   └── collection_task.dart
│   │   ├── screens/
│   │   │   ├── bins_screen.dart
│   │   │   └── vehicle_screen.dart
│   │   ├── services/
│   │   │   └── api_service.dart
│   │   ├── widgets/
│   │   └── config/
│   ├── android/
│   └── pubspec.yaml
├── cloud/                       # AWS Lambda Backend (Python)
│   ├── lambda_functions/
│   │   ├── get_bins.py
│   │   ├── get_vehicle.py
│   │   ├── get_task.py
│   │   ├── dispatch_task.py
│   │   ├── handle_device_event.py
│   │   └── auto_dispatch.py
│   ├── common/
│   │   └── task_manager.py
│   ├── policies/
│   └── README.md
├── edge/                        # Raspberry Pi (Python)
│   ├── trash_bin/
│   │   ├── main.py
│   │   ├── sensor.py
│   │   └── servo_controller.py
│   ├── vehicle/
│   │   ├── main.py
│   │   ├── car.py
│   │   ├── camera.py
│   │   ├── navigation.py
│   │   └── task_manager.py
│   ├── common/
│   │   └── mqtt_client.py
│   └── requirements.txt
├── docs/
│   └── ARCHITECTURE.md
├── .gitignore
└── README.md
```

| 部分 | 開發位置 | 執行 / 部署位置 |
| --- | --- | --- |
| `app/` | 本地電腦、VS Code | Android 手機（Flutter APK） |
| `cloud/` | 本地電腦、VS Code | AWS Lambda；其他資源於 AWS Console 設定 |
| `edge/` | 本地電腦或 Raspberry Pi | 各 Raspberry Pi |

注意：資料夾內的 Python 檔案不會因放在 `cloud/` 就自動變成 API，仍需部署成 Lambda Function，並透過 API Gateway 設定 Route。共用模組必須隨 Lambda 部署套件一起打包或以 Layer 提供。實際憑證、Private Key、Access Token 不應提交至 Git。

## 8. Development Roadmap

| Phase | 開發工作 | 完成條件 |
| --- | --- | --- |
| 1 | Flutter App 基礎 UI | 使用 Mock Data 顯示垃圾桶、小車資訊及清運按鈕。 |
| 2 | AWS IoT Core 設定 | Raspberry Pi 能夠雙向傳送 MQTT 訊息。 |
| 3 | IoT Rules + DynamoDB | 假感測資料可寫入資料庫並更新裝置狀態。 |
| 4 | Lambda + API Gateway | 能以 HTTPS 取得裝置資料，並完成 API 授權。 |
| 5 | App 與 Cloud 串接 | App 使用實際 API 資料替代 Mock Data。 |
| 6 | 手動清運 | App 發送清運要求，小車收到並回報任務狀態（先測試假執行）。 |
| 7 | 實體硬體整合 | 完成感測、循跡、垃圾承接、運輸及卸載。 |
| 8 | 自動清運與異常測試 | 完成 Cloud 調度，驗證忙碌、斷線、重複指令及安全停止。 |

App 與 Edge 可以平行開發，但應先共同確認 API、MQTT Topic、JSON 欄位及任務狀態的格式。

## 9. Relation to Course Material

本架構以課堂講義《第 8 章 AWS 雲端平台》（`Ch8_AWS_20261118.pdf`）為基礎：

| 講義章節 | 內容 | 本專題應用 |
| --- | --- | --- |
| 8.1 | AWS 帳號及 Management Console | 建立 AWS 環境。 |
| 8.2 | Raspberry Pi 連接 AWS IoT | 註冊垃圾桶與小車、設定 MQTT 憑證。 |
| 8.3.1–8.3.2 | 感測資料透過 MQTT 上傳 | 將 PM2.5 範例改為垃圾桶容量及小車狀態。 |
| 8.3.3 | IoT Rules Engine | 將 MQTT 資料路由至 DynamoDB 或其他服務。 |
| 8.3.4 | DynamoDB | 查詢與儲存設備資料。 |

API Gateway、Lambda Backend 邏輯、Cognito、Flutter 整合及自動清運策略，是為符合本專題需求而延伸的設計，並非講義規定必須使用的全部服務。

## 10. Open Decisions

- 確認垃圾桶數量、Raspberry Pi 配置及實際感測器、卸載機構。
- 確認小車電量是否能直接讀取，以及位置資訊如何取得。
- 確認 AWS Region、帳號權限及可用額度，設定費用警示。
- 確認垃圾桶滿溢門檻、電量門檻、回報頻率及離線判斷時間。
- 確認停靠及垃圾承接的實體協調方式。

本文件為開發前的建議架構與介面草案，並非已部署或通過實體設備測試的系統規格。
