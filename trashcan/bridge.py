"""Grove UNO serial -> calibrated bin telemetry -> AWS IoT Core."""
import argparse
import json
import queue
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import serial
from dump_cycle import DumpCycle


def measure(line, empty, full):
    data = json.loads(line)
    distance = data.get("distance_cm") if isinstance(data, dict) else None
    if type(distance) not in (float, int) or not 2 <= distance <= 350:
        raise ValueError("No valid echo")
    fill = 100 * (empty - distance) / (empty - full)
    return dict(distance_cm=distance, fill_level=round(max(0, min(100, fill))))


def connect(args, commands):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.device,
                         protocol=mqtt.MQTTv311)
    client.tls_set(ca_certs=str(args.certs / "AmazonRootCA1.pem"),
                   certfile=str(args.certs / "device.crt"),
                   keyfile=str(args.certs / "private.key"),
                   tls_version=ssl.PROTOCOL_TLS_CLIENT)
    client.max_queued_messages_set(10)

    def on_connect(client, userdata, flags, reason, props):
        print("MQTT connection:", reason, flush=True)
        if not reason.is_failure:
            client.subscribe(f"smartwaste/bins/{args.device}/command", qos=1)

    def on_message(client, userdata, message):
        try:
            data = json.loads(message.payload)
            if data.get("command") != "empty" or not isinstance(data.get("task_id"), str):
                return
            if not data["task_id"] or data.get("command_id") != data["task_id"]:
                return
            if datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
                return
            commands.put(data)
        except (ValueError, KeyError, TypeError) as error:
            print("Invalid command:", error, flush=True)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(args.endpoint, 8883, keepalive=30)
    client.loop_start()
    return client


def watch(args, client, commands):
    topic = f"smartwaste/bins/{args.device}/status"
    next_send = 0
    cycle = DumpCycle(args.empty, args.floor)
    last_task = None
    last_result = None
    pending_result = None

    def send_result(result):
        payload = dict(device_id=args.device, task_id=cycle.task_id,
                       command_id=cycle.task_id, dump_result=result,
                       timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        if result.startswith("failed:"):
            payload["dump_result"], payload["reason"] = "failed", result.split(":", 1)[1]
        return json.dumps(payload)

    while True:
        try:
            with serial.Serial(args.port, 115200, timeout=3) as port:
                port.reset_input_buffer()
                while True:
                    while not commands.empty():
                        command = commands.get_nowait()
                        if command["task_id"] == last_task:
                            if last_result:
                                pending_result = last_result
                            continue
                        if cycle.phase in ("open", "closing") or pending_result:
                            continue
                        cycle.phase = "idle"
                        last_task = command["task_id"]
                        last_result = None
                        for action in cycle.start(last_task, time.monotonic()):
                            port.write((action + "\n").encode())
                            print("Servo command:", action, flush=True)
                    line = port.readline(256)
                    if not line:
                        raise serial.SerialException("No serial data")
                    distance = None
                    try:
                        sample = measure(line, args.empty, args.full)
                    except ValueError as error:
                        print("Skipped:", error, flush=True)
                    else:
                        distance = sample["distance_cm"]
                    for action in cycle.sample(distance, time.monotonic()):
                        if action in ("OPEN", "CLOSE"):
                            port.write((action + "\n").encode())
                            print("Servo command:", action, flush=True)
                        else:
                            pending_result = send_result(action)
                            last_result = pending_result
                            print("Dump result:", pending_result, flush=True)
                    if pending_result and client and client.is_connected():
                        result = client.publish(topic, pending_result, qos=1, retain=False)
                        if result.rc == mqtt.MQTT_ERR_SUCCESS:
                            pending_result = None
                    if distance is None:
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
            if cycle.phase in ("open", "closing"):
                cycle.phase = "failed"
                pending_result = send_result("failed:serial_error")
                last_result = pending_result
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--device", choices=["bin01", "bin02"], default="bin01")
    parser.add_argument("--empty", type=float, default=13,
                        help="closed empty-bin distance in cm (default: 13)")
    parser.add_argument("--full", type=float, default=5)
    parser.add_argument("--floor", type=float, default=26,
                        help="open-bottom floor distance in cm (default: 26)")
    parser.add_argument("--endpoint", help="AWS IoT Data-ATS hostname. Omit for serial only.")
    parser.add_argument("--certs", type=Path, default=Path.home() / ".smartwaste")
    args = parser.parse_args()
    if not 2 <= args.full < args.empty <= 350:
        parser.error("Use distances in cm: 2 <= full < empty <= 350")
    if not args.empty < args.floor <= 350:
        parser.error("Use distances in cm: empty < floor <= 350")
    commands = queue.Queue()
    client = connect(args, commands) if args.endpoint else None
    try:
        watch(args, client, commands)
    except KeyboardInterrupt:
        pass
    finally:
        if client:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
