"""CloudShell only. Register the public car01 CSR against the existing stack."""

import boto3
from pathlib import Path

iot = boto3.client("iot", region_name="ap-southeast-2")
stack = boto3.client("cloudformation", region_name="ap-southeast-2").describe_stacks(
    StackName="smartwaste"
)["Stacks"][0]
policy = next(
    o["OutputValue"] for o in stack["Outputs"] if o["OutputKey"] == "car01Policy"
)
host = next(
    p["ParameterValue"] for p in stack["Parameters"] if p["ParameterKey"] == "IotHost"
)
print("Endpoint:", host)
csr = Path("car01.csr").read_text().strip()
if not csr.startswith("-----BEGIN CERTIFICATE REQUEST-----") or "PRIVATE KEY" in csr:
    raise SystemExit("Expected a public CSR")
dest = Path("device.crt")
if dest.exists():
    raise SystemExit("device.crt exists. Use a fresh directory.")
try:
    iot.describe_thing(thingName="car01")
except iot.exceptions.ResourceNotFoundException:
    iot.create_thing(thingName="car01")
if iot.list_thing_principals(thingName="car01")["principals"]:
    raise SystemExit(
        "Existing car01 identity. Check with the owner before registering another."
    )
cert = iot.create_certificate_from_csr(
    certificateSigningRequest=csr + "\n", setAsActive=False
)
print("Certificate ID:", cert["certificateId"])
with dest.open("x") as f:
    f.write(cert["certificatePem"])
iot.attach_thing_principal(thingName="car01", principal=cert["certificateArn"])
iot.attach_policy(policyName=policy, target=cert["certificateArn"])
iot.update_certificate(certificateId=cert["certificateId"], newStatus="ACTIVE")
print("Download device.crt to your demo computer, in .smartwaste-car.")
