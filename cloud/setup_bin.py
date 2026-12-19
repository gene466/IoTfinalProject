"""Run in CloudShell after deploying the updated smartwaste stack."""
import argparse
import getpass
from pathlib import Path
import secrets

import boto3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csr", type=Path, help="Public bin01 CSR from Raspberry Pi")
    parser.add_argument("--user", help="Create a new Cognito app login")
    args = parser.parse_args()
    session = boto3.Session()
    stack = session.client("cloudformation").describe_stacks(StackName="smartwaste")["Stacks"][0]
    out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    host = next(p["ParameterValue"] for p in stack["Parameters"] if p["ParameterKey"] == "IotHost")
    print("RPi endpoint:", host)
    print("Windows Flutter command:")
    print("flutter run -d chrome --web-port=5050",
          "--dart-define=API_URL=" + out["ApiUrl"],
          "--dart-define=CLIENT_ID=" + out["ClientId"],
          "--dart-define=AWS_REGION=" + session.region_name)
    if args.csr:
        iot = session.client("iot")
        path = Path("device.crt")
        if path.exists():
            raise SystemExit("device.crt already exists. Reuse it or check existing certificates.")
        csr = args.csr.read_text().strip()
        if not csr.startswith("-----BEGIN CERTIFICATE REQUEST-----") or "PRIVATE KEY" in csr:
            raise SystemExit("Only the public CSR is accepted")
        try:
            iot.describe_thing(thingName="bin01")
        except iot.exceptions.ResourceNotFoundException:
            iot.create_thing(thingName="bin01")
        if iot.list_thing_principals(thingName="bin01")["principals"]:
            raise SystemExit("bin01 already has a certificate. Check IoT Core before changing it.")
        cert = iot.create_certificate_from_csr(certificateSigningRequest=csr + "\n", setAsActive=False)
        path.write_text(cert["certificatePem"])
        print("Created certificate:", cert["certificateId"])
        iot.attach_thing_principal(thingName="bin01", principal=cert["certificateArn"])
        iot.attach_policy(policyName=out["bin01Policy"], target=cert["certificateArn"])
        iot.update_certificate(certificateId=cert["certificateId"], newStatus="ACTIVE")
        print("Download device.crt from CloudShell:", path.resolve())
    if args.user:
        cognito = session.client("cognito-idp")
        user = dict(UserPoolId=out["UserPoolId"], Username=args.user)
        try:
            cognito.admin_get_user(**user)
        except cognito.exceptions.UserNotFoundException:
            password = getpass.getpass("New app password (12+ characters, upper/lower/digit/symbol): ")
            if len(password) < 12 or password != getpass.getpass("Repeat password: "):
                raise SystemExit("Password too short or mismatch. Retry using --user only.")
            cognito.admin_create_user(**user, MessageAction="SUPPRESS",
                                      TemporaryPassword="Temp1!" + secrets.token_urlsafe(20))
            try:
                cognito.admin_set_user_password(**user, Password=password, Permanent=True)
            except Exception:
                cognito.admin_delete_user(**user)
                raise
            print("App login created:", args.user)
        else:
            print("Existing account unchanged:", args.user)


if __name__ == "__main__":
    main()
