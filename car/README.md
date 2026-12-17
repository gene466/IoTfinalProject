# 小車程式：Raspberry Pi 安裝

`car.py` 使用 Blinka 的 `board.I2C()`、PCA9685 PWM 驅動，以及 Adafruit 的直流馬達和舵機類別。`time`、`math` 是 Python 內建模組，不需另外安裝。Python 套件列在同資料夾的 `requirement.txt`。

目前實車接線、已確認的通道，以及未來新增線路的紀錄方式，請見 [硬體與接線維護](docs/car_hardware.md)。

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
│   ├── safety.py               控制迴圈停頓時停止馬達
│   └── actuators/               已實作的馬達與轉向舵機控制
│       └── drive.py
└── data/raw_images/             採集的影像資料，預設不納入版本控制
```

`navigation` 接收 `camera` 偵測到的膠帶位置，經控制器呼叫 `actuators.DriveController`。`main.py follow-line` 預設只顯示相機判斷；加上 `--drive` 才啟動馬達。Y 字賽道可用 `--branch left` 或 `--branch right` 指定支線，命令與實車結果見 [Y 字分岔循跡](docs/y_branching.md)。尖銳 90° U 彎的舊測試紀錄見 [循跡操作](docs/line_following.md)；MQTT／垃圾收集流程仍待實作。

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
