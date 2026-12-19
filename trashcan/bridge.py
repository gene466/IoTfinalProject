"""Grove UNO serial -> calibrated bin telemetry -> AWS IoT Core."""
import argparse
import json
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import serial


def measure(line, empty, full):
    data = json.loads(line)
    distance = data.get("distance_cm") if isinstance(data, dict) else None
    if type(distance) not in (float, int) or not 2 <= distance <= 350:
        raise ValueError("No valid echo")
    fill = 100 * (empty - distance) / (empty - full)
    return dict(distance_cm=distance, fill_level=round(max(0, min(100, fill))))


def connect(args):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.device,
                         protocol=mqtt.MQTTv311)
    client.tls_set(ca_certs=str(args.certs / "AmazonRootCA1.pem"),
                   certfile=str(args.certs / "device.crt"),
                   keyfile=str(args.certs / "private.key"),
                   tls_version=ssl.PROTOCOL_TLS_CLIENT)
    client.max_queued_messages_set(1)

    def on_connect(client, userdata, flags, reason, props):
        print("MQTT connection:", reason, flush=True)

    client.on_connect = on_connect
    client.connect_async(args.endpoint, 8883, keepalive=30)
    client.loop_start()
    return client


def watch(args, client):
    topic = f"smartwaste/bins/{args.device}/status"
    next_send = 0
    while True:
        try:
            with serial.Serial(args.port, 115200, timeout=3) as port:
                port.reset_input_buffer()
                while True:
                    line = port.readline(256)
                    if not line:
                        raise serial.SerialException("No serial data")
                    try:
                        sample = measure(line, args.empty, args.full)
                    except ValueError as error:
                        print("Skipped:", error, flush=True)
                        continue
                    sample.update(device_id=args.device,
                                  timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
                    payload = json.dumps(sample, allow_nan=False)
                    print(payload, flush=True)
                    if client is None or time.monotonic() < next_send:
                        continue
                    if not client.is_connected():
                        print("Waiting for MQTT connection", flush=True)
                        continue
                    result = client.publish(topic, payload, qos=1, retain=False)
                    if result.rc == mqtt.MQTT_ERR_SUCCESS:
                        next_send = time.monotonic() + 5
                        print("MQTT queued:", topic, flush=True)
        except serial.SerialException as error:
            print("Serial error, retry in 3s:", error, flush=True)
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--device", choices=["bin01", "bin02"], default="bin01")
    parser.add_argument("--empty", type=float, required=True)
    parser.add_argument("--full", type=float, default=5)
    parser.add_argument("--endpoint", help="AWS IoT Data-ATS hostname. Omit for serial only.")
    parser.add_argument("--certs", type=Path, default=Path.home() / ".smartwaste")
    args = parser.parse_args()
    if not 2 <= args.full < args.empty <= 350:
        parser.error("Use distances in cm: 2 <= full < empty <= 350")
    client = connect(args) if args.endpoint else None
    try:
        watch(args, client)
    except KeyboardInterrupt:
        pass
    finally:
        if client:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
