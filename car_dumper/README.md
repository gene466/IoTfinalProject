# 垃圾車 Servo 4 倒垃圾接收程式

獨立於 `car/` 的循跡程式。PCA9685 位址 `0x60`、50 Hz，收集裝置接 **Servo 4**。關閉角度為 **7°**（`--close-angle`），開啟角度是關閉角度加 **70°**（`--open-offset`），因此預設開啟為 **77°**。收到 cloud 核准的 `unload` 後固定開啟 3 秒（可用 `--open-seconds` 調整），關閉後回報結果。程式只設定 Channel 4，不控制後輪或轉向 Channel 7。2026-12-22 實車單次測試已確認 7° 關閉到位、77° 開啟不碰相機。

## 第一次設定

在垃圾車 RPi 的 repo 根目錄執行。獨立建立 `car01-dumper` 憑證，**不要**與網頁模擬方的 `car01` 使用相同 MQTT client ID，也不要共用私鑰。

```bash
mkdir -p ~/.smartwaste-car-dumper
chmod 700 ~/.smartwaste-car-dumper
openssl req -new -newkey rsa:2048 -nodes \
  -keyout ~/.smartwaste-car-dumper/private.key \
  -out ~/.smartwaste-car-dumper/car01-dumper.csr \
  -subj '/CN=car01-dumper'
chmod 600 ~/.smartwaste-car-dumper/private.key
curl -fsSL https://www.amazontrust.com/repository/AmazonRootCA1.pem \
  -o ~/.smartwaste-car-dumper/AmazonRootCA1.pem
```

先部署新版 `cloud/stack.json`，再把**公開的** `car01-dumper.csr` 與 `cloud/setup_dumper.py` 上傳 AWS 雪梨 CloudShell；在 CloudShell 執行 `python3 setup_dumper.py --csr car01-dumper.csr`。下載產生的 `car01-dumper.crt`，放到 RPi `~/.smartwaste-car-dumper/device.crt`。私鑰只留在 RPi。

安裝依賴到垃圾車現有的 Python 虛擬環境：

```bash
~/venvs/iotfinalproject-car/bin/python -m pip install -r car_dumper/requirements.txt
```

## 啟動與本機檢查

先讓收集裝置下方淨空，單獨測試 Channel 4：

```bash
~/venvs/iotfinalproject-car/bin/python car_dumper/bridge.py \
  --test-servo --close-angle 7 --open-offset 70 --open-seconds 1
```

確認 77° 開、7° 關後，啟動 MQTT 接收程式。若仍需微調關閉位置，只改 `--close-angle`；開啟角度會維持比關閉角度多 70°。例如關閉 8° 就是開啟 78°。

```bash
~/venvs/iotfinalproject-car/bin/python car_dumper/bridge.py \
  --endpoint a1rn8zirl6fhth-ats.iot.ap-southeast-2.amazonaws.com \
  --close-angle 7 --open-offset 70 --open-seconds 3
```

只有 `command=unload`、相符 `task_id/command_id`、有效 `target` 與未過期時間才會動作。程式不處理 `left/right/center`，可與短時間循跡演示分開啟動；若同時使用，兩個程序必須都維持 PCA9685 的 50 Hz 設定。完成後把最近一筆結果存於憑證目錄，MQTT QoS 1 重送相同任務時只重送結果，不再開底板。
