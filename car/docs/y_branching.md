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

分岔轉向依照片中的支線方向與交會點位置逐幀調整。交會點較遠時仍以中央線為主，靠近時逐步增加指定支線的轉向；進入支線後沿可見膠帶的近處位置與斜率修正。若追蹤結果指向另一側支線，辨識器會捨棄該結果，無法確認可跟隨的線時停車。

2026-12-19 鏡頭位置調整後的兩次試跑曾在 Y 字頭失線。舊程式於右側第 43 幀及左側第 48 幀看到分岔時立即打滿 ±30°；左側第 51 幀還誤把右支線當成左支線，送出 +30°。修正後以這兩段保存的影格離線回放，右側第 43 幀約 +12°，第 45 幀約 +20°；左側第 51 幀約 −15°。回放使用原有行駛路徑的影格，仍須另做短時間實車試跑確認新路徑。

2026-12-18 的實車試跑中，左支線從較遠起點行駛約 3.08 秒、右支線約 4.29 秒，均在膠帶方形末端後以 `no_candidate` 停車。現場已確認兩側都走到末端；右支線比左支線更貼近膠帶。這是目前賽道和鏡頭俯角下的結果，改動膠帶形狀、鏡頭位置或車速後須重新檢查。
