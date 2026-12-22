"""CloudShell: register the trash-car dumper's public CSR with its own IoT policy."""

import argparse
from pathlib import Path

import boto3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csr", type=Path, required=True)
    args = parser.parse_args()
    session = boto3.Session(region_name="ap-southeast-2")
    stack = session.client("cloudformation").describe_stacks(StackName="smartwaste")["Stacks"][0]
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}
    policy = outputs["car01DumperPolicy"]
    iot = session.client("iot")
    thing = "car01-dumper"
    dest = Path("car01-dumper.crt")
    if dest.exists():
        raise SystemExit(f"{dest} already exists; check the existing certificate")
    csr = args.csr.read_text().strip()
    if not csr.startswith("-----BEGIN CERTIFICATE REQUEST-----") or "PRIVATE KEY" in csr:
        raise SystemExit("Expected a public CSR only")
    try:
        iot.describe_thing(thingName=thing)
    except iot.exceptions.ResourceNotFoundException:
        iot.create_thing(thingName=thing)
    if iot.list_thing_principals(thingName=thing)["principals"]:
        raise SystemExit("car01-dumper already has a certificate; do not create another")
    cert = iot.create_certificate_from_csr(certificateSigningRequest=csr + "\n",
                                           setAsActive=False)
    dest.write_text(cert["certificatePem"])
    print("Certificate ID:", cert["certificateId"])
    iot.attach_thing_principal(thingName=thing, principal=cert["certificateArn"])
    iot.attach_policy(policyName=policy, target=cert["certificateArn"])
    iot.update_certificate(certificateId=cert["certificateId"], newStatus="ACTIVE")
    print("Download:", dest.resolve())


if __name__ == "__main__":
    main()
