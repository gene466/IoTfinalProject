"""Run in AWS CloudShell against a fresh test stack before connecting devices."""
import json
import secrets
import sys
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import boto3


def get(url, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    with urlopen(Request(url, headers=headers), timeout=10) as response:
        return json.load(response)


def main(stack_name):
    cf = boto3.client("cloudformation")
    stack = cf.describe_stacks(StackName=stack_name)["Stacks"][0]
    out = {x["OutputKey"]: x["OutputValue"] for x in stack["Outputs"]}
    url = out["ApiUrl"]
    try:
        get(url + "/bins")
    except HTTPError as error:
        if error.code != 401:
            raise
        print("PASS unauthorized request blocked")
    else:
        raise RuntimeError("Expected 401")

    cognito = boto3.client("cognito-idp")
    user = dict(UserPoolId=out["UserPoolId"], Username="check-" + secrets.token_hex(8))
    password = "Test9!" + secrets.token_urlsafe(24)
    cognito.admin_create_user(**user, MessageAction="SUPPRESS", TemporaryPassword=password)
    try:
        cognito.admin_set_user_password(**user, Password="New" + password, Permanent=True)
        result = cognito.initiate_auth(ClientId=out["ClientId"], AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": user["Username"], "PASSWORD": "New" + password})
        token = result["AuthenticationResult"]["AccessToken"]
        print("GET /vehicle", get(url + "/vehicle", token))
        host = boto3.client("iot").describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
        iot = boto3.client("iot-data", endpoint_url="https://" + host)
        stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        payload = dict(device_id="bin01", fill_level=85, timestamp=stamp)
        iot.publish(topic="smartwaste/bins/bin01/status", qos=1, retain=False,
                    payload=json.dumps(payload).encode())
        for _ in range(15):
            bins = get(url + "/bins", token)["bins"]
            if any(b["device_id"] == "bin01" and b["updated_at"] == stamp and
                   b["fill_level"] == 85 and b["status"] == "full" and b["online"]
                   for b in bins):
                print("PASS MQTT -> IoT Rule -> Lambda -> DynamoDB -> authenticated API")
                return
            time.sleep(1)
        raise RuntimeError("Missing fresh bin01 report. Check Ingest logs and IoT rule.")
    finally:
        cognito.admin_delete_user(**user)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "smartwaste")
