# 小車程式：Raspberry Pi 安裝

`car.py` 使用 Blinka 的 `board.I2C()`、PCA9685 PWM 驅動，以及 Adafruit 的直流馬達和舵機類別。`time`、`math` 是 Python 內建模組，不需另外安裝。Python 套件列在同資料夾的 `requirement.txt`。

目前實車接線、已確認的通道，以及未來新增線路的紀錄方式，請見 [硬體與接線維護](docs/car_hardware.md)。

## 倒車回 Y 字路口

在循線指令加入 `--return-to-y` 可於去程停止後倒車，前鏡頭看到三叉戟或 Y 字路口就停車。也可用 `reverse-to-y` 讀取之前的面板紀錄。兩種指令加上 `--after-y` 後都會先進入中間支線。`center` 直接沿中線前進，`left`、`right` 和 `home` 則在中線對正後倒車，重新看見三叉戟才進入指定支線或沿主幹倒回估計起點。請先閱讀 [倒車操作、後續動作與限制](docs/reverse_to_y.md)。

## 即時監看與錄影

在 Raspberry Pi 的 `car/` 資料夾執行。先讓鏡頭對準黑線，試看時不加 `--drive`，失線仍會結束這次測試。省略 `--duration` 時不設單段時間上限。

```bash
python main.py follow-line --panel --duration 7 --branch left
```

預設只接受 Pi 本機連線。在電腦上可用 `ssh -L 8080:127.0.0.1:8080 使用者@樹莓派IP` 登入 Pi，在這個 SSH 視窗執行上面的指令，再用電腦瀏覽器開啟 http://127.0.0.1:8080/ 。若要用手機在可信任的區域網路直連，可在指令加上 `--panel-host 樹莓派IP`，開啟 `http://樹莓派IP:8080/`。直連沒有登入驗證或加密，網路上能連到該位址的人都能看到這次影像。可用 `--panel-port` 更換連接埠。

1. 面板開啟後，在 Pi 終端按 Enter 開始。要實際行駛才加 `--drive`，例如在既有的實車指令最後加上 `--panel`。面板無法控制馬達，關閉瀏覽器也不會停車。
2. 左圖是相機畫面，中圖標出擬合路徑與目標，右圖用當幀灰階門檻顯示全畫面，白色代表深色像素。青色橫線以下是一般循線 ROI。Y 字辨識會看更上方，急彎另用較寬鬆的門檻。
3. 停車後可拖曳時間軸，檢查最後幾幀的辨識結果與整次停止原因。回終端再按 Enter 關閉面板。
4. 每次執行會在工作目錄的 `data/panel/時間戳記/` 產生三欄同步影片 `run.avi`（MJPEG）、每幀的 `frames.jsonl` 和停止原因 `result.json`。行駛中在記憶體暫存 JPEG，停車後才寫入影片，請等錄影路徑印出再關機。影片使用平均幀率，精確時間請看 `received_ns`。若編碼跟不上行駛速度，會優先保存較新的影格並顯示漏幀數。需要個別原圖時仍可搭配 `--debug-dir`。

## 程式架構

```text
car/
├── car.py                       助教範例，保留供參考
├── main.py                      小車應用程式入口
├── navigation/                  移動與路線跟隨的協調層
│   ├── camera/                  單張拍照、連續取像與離線黑線偵測
│   │   ├── line_detector.py    回報黑線位置、失線與近處可見性
│   │   └── tools/              取像檢查、資料集採集與離線檢查
│   ├── controller.py           黑線偏移量轉成舵機角度
│   ├── navigator.py            即時取像與短時間跟線流程
│   ├── reverse.py              去程紀錄與倒車回 Y
│   ├── after_y.py              從 Y 進入左右支線或倒回起點
│   ├── safety.py               控制迴圈停頓時停止馬達
│   └── actuators/               已實作的馬達與轉向舵機控制
│       └── drive.py
└── data/raw_images/             採集的影像資料，預設不納入版本控制
```

`navigation` 接收 `camera` 偵測到的膠帶位置，經控制器呼叫 `actuators.DriveController`。`main.py follow-line` 預設只顯示相機判斷；加上 `--drive` 才啟動馬達。三叉戟賽道可用 `--branch left`、`--branch center` 或 `--branch right` 指定支線。原 Y 字實車結果見 [Y 字分岔循跡](docs/y_branching.md)。尖銳 90° U 彎的舊測試紀錄見 [循跡操作](docs/line_following.md)；MQTT／垃圾收集流程仍待實作。

Phase 1 連續取像使用 Raspberry Pi OS 的 `python3-picamera2` 和 `python3-numpy` APT 套件，並透過下方的 `--system-site-packages` 虛擬環境匯入；目前不需在 `requirement.txt` 加入另一份相機套件。若是全新 RPi 且缺少這些套件，可先執行 `sudo apt install python3-picamera2 python3-numpy`。取像與採集指令見 [黑線循跡 Phase 1 文件](docs/line_following.md)。

離線黑線偵測另需 Raspberry Pi OS 的 `python3-opencv`，可在 RPi 執行 `sudo apt install python3-opencv`，再用現有虛擬環境執行 `python -c "import cv2; print(cv2.__version__)"` 檢查。此套件由系統提供，未列入 `requirement.txt`；離線執行方式見 [黑線循跡文件](docs/line_following.md)。

`DriveController` 使用目前已實測的 M4（PCA9685 通道 13／12）與 Servo 7，沿用助教範例的 `0x60`、`50 Hz` 與最大 throttle `0.25`；正式控制的舵機命令範圍已在實機測試後放寬至 `±30°`。應用程式使用 `with DriveController() as drive:`；離開區塊時會停止馬達並置中舵機。使用者已確認正 throttle 使車前進、正 steering 使前輪右轉；直角賽道仍待完成。

將車輪架空並確認接線與供電後，可在已啟用的虛擬環境執行：

```bash
cd ~/Downloads/IoTfinalProject/car
python main.py drive-check --throttle 0.1 --steering 0 --duration 1
```

這會讓馬達短暫運轉；`--duration` 上限為 5 秒。`python main.py drive-check --throttle 0 --steering 10 --duration 1` 可單獨檢查轉向。這兩個方向已由使用者在車輪架空時確認。

跟線短試跑先執行 `python main.py follow-line --duration 3` 查看鏡頭判斷；確認後才用 `python main.py follow-line --drive --duration 3 --throttle 0.10` 移動。線在畫面內但略偏左／右時，程式會自行修正。`--debug-dir data/line_debug/試跑名稱` 可在停車後保存最近最多 120 幀原始與標註影像供分析。`--drive` 模式在失線、影格過期、角落提示後持續失線或控制迴圈停頓時停止馬達；詳細測試順序與參數見 [循跡操作](docs/line_following.md)。

## 1. 安裝系統套件並啟用 I²C

以下指令在 Raspberry Pi 上執行：

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip i2c-tools libgpiod-dev python3-libgpiod
sudo raspi-config nonint do_i2c 0
sudo reboot
```

重新開機後重新登入 RPi，確認 I²C 裝置和小車控制板：

```bash
ls /dev/i2c-1
sudo i2cdetect -y 1
```

目前 `car.py` 使用 I²C 位址 `0x60`，因此掃描結果應出現 `60`。若沒有，先確認控制板供電、SDA/SCL 接線和實際位址；若板子的位址不同，需在建立 `IoTSimpleCar` 時傳入相應的 `address`。

## 2. 安裝 Python 套件

Raspberry Pi OS Bookworm 及更新版本應在虛擬環境內使用 `pip`。這裡將虛擬環境放在專案外，並讓它能讀取系統安裝的 GPIO 套件：

```bash
cd ~/Downloads/IoTfinalProject/car
mkdir -p ~/venvs
python3 -m venv --system-site-packages ~/venvs/iotfinalproject-car
source ~/venvs/iotfinalproject-car/bin/activate
python -m pip install -r requirement.txt
```

檢查匯入是否成功；這一步不會驅動馬達：

```bash
python -c "from board import I2C; from adafruit_pca9685 import PCA9685; from adafruit_motor.motor import DCMotor; from adafruit_motor.servo import Servo; print('imports OK')"
```

下次登入 RPi 時，先執行 `source ~/venvs/iotfinalproject-car/bin/activate`，再使用這個環境的 Python。`python car.py` 會移動舵機並讓馬達正反轉；執行前請先固定車體、讓車輪離地，並確認供電與接線。

參考：[Raspberry Pi OS 的 Python 虛擬環境說明](https://www.raspberrypi.com/documentation/computers/os.html#use-python-on-a-raspberry-pi)、[Adafruit Blinka 安裝說明](https://learn.adafruit.com/circuitpython-on-raspberrypi-linux/installing-circuitpython-on-raspberry-pi)、[PCA9685 套件](https://docs.circuitpython.org/projects/pca9685/en/latest/)、[Motor 套件](https://docs.circuitpython.org/projects/motor/en/latest/)。
