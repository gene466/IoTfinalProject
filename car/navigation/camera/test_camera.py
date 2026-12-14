"""Take one test photo with the Raspberry Pi CSI camera.

Run this file on the Raspberry Pi. Photos are saved beside this script.
"""

from datetime import datetime
from pathlib import Path
import shutil
import subprocess


CAMERA_DIR = Path(__file__).resolve().parent


def main() -> int:
    command = shutil.which("rpicam-still")
    if command is None:
        print("找不到 rpicam-still；請在 Raspberry Pi 上執行此程式。")
        return 1

    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
    image_path = CAMERA_DIR / f"image_{timestamp}.jpg"

    try:
        subprocess.run(
            [command, "--nopreview", "--timeout", "2000", "--output", str(image_path)],
            check=True,
        )
    except subprocess.CalledProcessError as error:
        image_path.unlink(missing_ok=True)
        print(f"拍照失敗，rpicam-still 結束碼：{error.returncode}")
        return 1

    if not image_path.is_file() or image_path.stat().st_size == 0:
        image_path.unlink(missing_ok=True)
        print("拍照指令已結束，但沒有產生有效的 JPG 檔案。")
        return 1

    print(f"照片已儲存：{image_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
