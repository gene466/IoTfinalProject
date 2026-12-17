# Y 字分岔循跡

從中央直線進入 Y 字膠帶時，使用 `--branch left` 或 `--branch right` 指定要走的支線。這個參數也會傳入 `navigation.navigator.follow_line(..., branch=...)`，未來 MQTT 收到路線選擇後可沿用同一個介面。

```bash
cd ~/Downloads/IoTfinalProject/car
source ~/venvs/iotfinalproject-car/bin/activate

# 只看相機判斷，不啟動馬達
python main.py follow-line --branch left --duration 2
python main.py follow-line --branch right --duration 2

# 實際行駛，左右擇一
python main.py follow-line --branch left --drive --duration 7 --throttle 0.15 --kp 30
python main.py follow-line --branch right --drive --duration 7 --throttle 0.15 --kp 30
```

從中央直線、前輪約距 Y 交會點 40–45 公分的位置出發。中央膠帶在鏡頭畫面內即可，車會先修正偏移。相機見到 Y 後，程式選定指定支線並轉向；交會點移出畫面後，繼續追蹤該側斜線。若影格過舊、失去可追蹤的膠帶或到達膠帶末端，馬達會停止。`--duration` 最多 10 秒，並非保證行駛滿指定秒數。到達目前膠帶末端時會印出 `no_candidate` 並以狀態碼 1 結束；這與中途失線共用同一個安全停車條件，須對照影格或現場位置判斷。

需要檢查逐幀輸出時，加上例如 `--debug-dir data/line_debug/y_left_check`。停止後會保存 `raw_frame_*.jpg`、標註影格與 `results.jsonl`；`car/data/` 預設不納入版本控制。

2026-12-18 的實車試跑中，左支線從較遠起點行駛約 3.08 秒、右支線約 4.29 秒，均在膠帶方形末端後以 `no_candidate` 停車。現場已確認兩側都走到末端；右支線比左支線更貼近膠帶。這是目前賽道和鏡頭俯角下的結果，改動膠帶形狀、鏡頭位置或車速後須重新檢查。
