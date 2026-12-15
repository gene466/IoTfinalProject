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
│   └── actuators/               已實作的馬達與轉向舵機控制
│       └── drive.py
└── data/raw_images/             採集的影像資料，預設不納入版本控制
```

`navigation` 之後會接收 `camera` 偵測到的黑線位置，再呼叫 `actuators.DriveController` 控制車輛。[相機拍照測試](navigation/camera/README.md)與 [取像、資料集及離線辨識](docs/line_following.md)已分開提供；目前已有離線黑線偵測，尚未接到馬達，閉迴路控制與 MQTT／垃圾收集流程仍待實作。`main.py` 目前只提供明確啟動的短時間硬體測試，直接執行 `python main.py` 只會顯示用法。

Phase 1 連續取像使用 Raspberry Pi OS 的 `python3-picamera2` 和 `python3-numpy` APT 套件，並透過下方的 `--system-site-packages` 虛擬環境匯入；目前不需在 `requirement.txt` 加入另一份相機套件。若是全新 RPi 且缺少這些套件，可先執行 `sudo apt install python3-picamera2 python3-numpy`。取像與採集指令見 [黑線循跡 Phase 1 文件](docs/line_following.md)。

離線黑線偵測另需 Raspberry Pi OS 的 `python3-opencv`，可在 RPi 執行 `sudo apt install python3-opencv`，再用現有虛擬環境執行 `python -c "import cv2; print(cv2.__version__)"` 檢查。此套件由系統提供，未列入 `requirement.txt`；離線執行方式見 [黑線循跡文件](docs/line_following.md)。

`DriveController` 使用目前已實測的 M4（PCA9685 通道 13／12）與 Servo 7，沿用助教範例的 `0x60`、`50 Hz`、最大 throttle `0.25` 與轉向 `±22°`。應用程式使用 `with DriveController() as drive:`；離開區塊時會停止馬達並置中舵機。`set_throttle()` 回傳實際套用的 throttle，`set_steering()` 接受相對中心的角度並回傳舵機目標角度。正負 throttle 對應的前進方向仍需實車校準。

將車輪架空並確認接線與供電後，可在已啟用的虛擬環境執行：

```bash
cd ~/Downloads/IoTfinalProject/car
python main.py drive-check --throttle 0.1 --steering 0 --duration 1
```

這會讓馬達短暫運轉；`--duration` 上限為 5 秒。`python main.py drive-check --throttle 0 --steering 20 --duration 1` 可單獨檢查轉向。這個新入口尚未在實車上驗證；目前已實測成功的是 `car.py` 的原有接線設定。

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
