# 相機拍照測試

此目錄提供 Raspberry Pi Camera Module v2.1（CSI、IMX219）的單張拍照測試、連續取像，以及儲存照片的離線黑線偵測。離線偵測不控制馬達；即時循跡尚未實作。

在 RPi 上執行：

```bash
cd ~/Downloads/IoTfinalProject/car
python navigation/camera/test_camera.py
```

程式會使用 RPi 上的 `rpicam-still`，等待 2 秒讓相機調整曝光，然後將 JPG 存在**此目錄**，檔名格式為 `image_YYYYMMDD_HHMMSS_ffffff.jpg`。使用 `--nopreview`，因此透過 SSH 執行也不需要圖形桌面。可用 `ls -lh navigation/camera/image_*.jpg` 確認檔案。拍攝照片已由同目錄的 `.gitignore` 排除，避免誤加入版本控制。

若程式回報找不到 `rpicam-still`，請先在 RPi 確認相機工具已安裝；若拍照指令失敗，可用 `rpicam-hello --list-cameras` 檢查相機是否被辨識。此測試只驗證拍照與儲存，不會控制馬達或舵機。

要測試 Picamera2 連續取像、採集資料集或執行離線黑線偵測，請見 [黑線循跡取像與離線辨識](../../docs/line_following.md)。
