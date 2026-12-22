"""Independent MQTT receiver for the trash car's collection flap on Servo 4."""

import argparse
import json
import queue
import ssl
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


CLIENT_ID = "car01-dumper"
COMMAND_TOPIC = "smartwaste/car/car01/command"
RESULT_TOPIC = "smartwaste/car/car01/unload/status"
DEFAULT_CLOSE_ANGLE = 7.0
DEFAULT_OPEN_OFFSET = 70.0


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_command(data, now=None):
    now = now or datetime.now(timezone.utc)
    if not isinstance(data, dict) or data.get("command") != "unload":
        return None
    task_id = data.get("task_id")
    if (not isinstance(task_id, str) or not task_id
            or data.get("command_id") != task_id
            or data.get("target") not in ("bin01", "bin02")):
        return None
    try:
        expires = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    if expires.tzinfo is None or not now < expires <= now + timedelta(seconds=35):
        return None
    return data


class Flap:
    def __init__(self, close_angle, open_offset):
        from board import I2C
        from adafruit_pca9685 import PCA9685
        from adafruit_motor.servo import Servo

        self.pca = PCA9685(I2C(), address=0x60)
        self.pca.frequency = 50
        self.servo = Servo(self.pca.channels[4])
        self.close_angle = close_angle
        self.open_angle = close_angle + open_offset
        self.close()

    def unload(self, seconds):
        try:
            self.servo.angle = self.open_angle
            time.sleep(seconds)
        finally:
            self.close()
            time.sleep(1)

    def close(self):
        self.servo.angle = self.close_angle


def result(command, outcome, reason=None):
    payload = dict(device_id=CLIENT_ID, task_id=command["task_id"],
                   command_id=command["task_id"], target=command["target"],
                   result=outcome, timestamp=timestamp())
    if reason:
        payload["reason"] = reason
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", help="AWS IoT Data-ATS hostname")
    parser.add_argument("--certs", type=Path, default=Path.home() / ".smartwaste-car-dumper")
    parser.add_argument("--open-seconds", type=float, default=3,
                        help="fixed time at the open angle, default 3 seconds")
    parser.add_argument("--close-angle", type=float, default=DEFAULT_CLOSE_ANGLE,
                        help="Servo 4 closed angle in degrees, default 7")
    parser.add_argument("--open-offset", type=float, default=DEFAULT_OPEN_OFFSET,
                        help="degrees added to close angle when opening, default 70")
    parser.add_argument("--test-servo", action="store_true",
                        help="run one local open/close cycle without MQTT")
    args = parser.parse_args()
    if not 0.5 <= args.open_seconds <= 10:
        parser.error("--open-seconds must be between 0.5 and 10")
    if not 0 <= args.close_angle <= 180:
        parser.error("--close-angle must be between 0 and 180")
    if args.open_offset < 0 or args.close_angle + args.open_offset > 180:
        parser.error("--open-offset must be nonnegative and open angle must not exceed 180")
    if args.test_servo:
        Flap(args.close_angle, args.open_offset).unload(args.open_seconds)
        print(f"Servo 4 local cycle complete: open={args.close_angle + args.open_offset:g}°, "
              f"close={args.close_angle:g}°", flush=True)
        return
    if not args.endpoint:
        parser.error("--endpoint is required unless --test-servo is used")

    import paho.mqtt.client as mqtt

    inbox = queue.Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID,
                         protocol=mqtt.MQTTv311)
    client.tls_set(ca_certs=str(args.certs / "AmazonRootCA1.pem"),
                   certfile=str(args.certs / "device.crt"),
                   keyfile=str(args.certs / "private.key"),
                   tls_version=ssl.PROTOCOL_TLS_CLIENT)

    def on_connect(client, userdata, flags, reason, properties):
        print("MQTT connection:", reason, flush=True)
        if not reason.is_failure:
            client.subscribe(COMMAND_TOPIC, qos=1)

    def on_message(client, userdata, message):
        if message.topic != COMMAND_TOPIC or message.retain:
            return
        try:
            command = parse_command(json.loads(message.payload))
        except (ValueError, UnicodeError):
            return
        if command:
            inbox.put(command)

    client.on_connect = on_connect
    client.on_message = on_message
    flap = Flap(args.close_angle, args.open_offset)
    state_file = args.certs / "last-result.json"
    try:
        previous = json.loads(state_file.read_text()) if state_file.exists() else None
    except (OSError, ValueError):
        previous = None
    client.connect_async(args.endpoint, 8883, keepalive=30)
    client.loop_start()
    try:
        while True:
            command = inbox.get()
            if command["task_id"] == (previous or {}).get("task_id"):
                payload = previous
            else:
                print("Servo 4: OPEN", command["task_id"], flush=True)
                try:
                    flap.unload(args.open_seconds)
                except Exception as error:
                    flap.close()
                    payload = result(command, "failed", type(error).__name__)
                else:
                    payload = result(command, "completed")
                print("Servo 4: CLOSE", flush=True)
                try:
                    state_file.write_text(json.dumps(payload))
                except OSError as error:
                    print("Cannot save duplicate guard:", error, flush=True)
                previous = payload
            while True:
                info = client.publish(RESULT_TOPIC, json.dumps(payload), qos=1, retain=False)
                info.wait_for_publish(timeout=5)
                if info.is_published():
                    print("Unload result:", payload, flush=True)
                    break
                print("Waiting to publish unload result", flush=True)
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        flap.close()
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
