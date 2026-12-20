"""Run in CloudShell after deploying the updated smartwaste stack."""
import argparse
import getpass
from pathlib import Path
import secrets

import boto3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=("bin01", "bin02"), default="bin01",
                        help="Bin device to register (default: bin01)")
    parser.add_argument("--csr", type=Path, help="Public CSR from the selected Raspberry Pi")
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
        path = Path("device.crt" if args.device == "bin01" else f"{args.device}.crt")
        if path.exists():
            raise SystemExit(f"{path} already exists. Reuse it or check existing certificates.")
        csr = args.csr.read_text().strip()
        if not csr.startswith("-----BEGIN CERTIFICATE REQUEST-----") or "PRIVATE KEY" in csr:
            raise SystemExit("Only the public CSR is accepted")
        try:
            iot.describe_thing(thingName=args.device)
        except iot.exceptions.ResourceNotFoundException:
            iot.create_thing(thingName=args.device)
        if iot.list_thing_principals(thingName=args.device)["principals"]:
            raise SystemExit(f"{args.device} already has a certificate. Check IoT Core before changing it.")
        cert = iot.create_certificate_from_csr(certificateSigningRequest=csr + "\n", setAsActive=False)
        path.write_text(cert["certificatePem"])
        print("Created certificate:", cert["certificateId"])
        iot.attach_thing_principal(thingName=args.device, principal=cert["certificateArn"])
        iot.attach_policy(policyName=out[args.device + "Policy"], target=cert["certificateArn"])
        iot.update_certificate(certificateId=cert["certificateId"], newStatus="ACTIVE")
        print("Download certificate from CloudShell:", path.resolve())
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
