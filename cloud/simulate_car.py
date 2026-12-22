"""CloudShell demo helper: publish the future car's MQTT events."""
import argparse
import json
import time
from datetime import datetime, timezone

import boto3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-id", help="required except for idle")
    parser.add_argument("--bin-id", choices=["bin01", "bin02"], required=True)
    parser.add_argument("--event", choices=["idle", "docked", "center-arrived",
                                            "arrive", "completed", "failed"], required=True)
    args = parser.parse_args()
    if args.event != "idle" and not args.task_id:
        parser.error("--task-id is required for task events")
    host = boto3.client("iot").describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
    client = boto3.client("iot-data", endpoint_url="https://" + host)
    if args.event == "idle":
        payload = dict(device_id="car01", status="idle", task_id=None,
                       timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        client.publish(topic="smartwaste/car/car01/status", qos=1, retain=False,
                       payload=json.dumps(payload).encode())
        print(json.dumps(payload))
        return
    states = {"docked": ("docked",), "center-arrived": ("center_arrived",),
              "arrive": ("accepted", "in_progress", "docked"),
              "completed": ("completed",), "failed": ("failed",)}[args.event]
    for status in states:
        payload = dict(device_id="car01", task_id=args.task_id, target=args.bin_id,
                       status=status, timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        client.publish(topic="smartwaste/tasks/events", qos=1, retain=False,
                       payload=json.dumps(payload).encode())
        print(json.dumps(payload))
        time.sleep(2)


if __name__ == "__main__":
    main()
