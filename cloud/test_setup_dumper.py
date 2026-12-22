"""Check that the real car dumper gets its own IoT identity."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import setup_dumper


class DumperSetupTests(unittest.TestCase):
    def test_registers_separate_car_dumper_policy(self):
        cloudformation = Mock()
        cloudformation.describe_stacks.return_value = {"Stacks": [{"Outputs": [
            {"OutputKey": "car01DumperPolicy", "OutputValue": "dumper-only"},
        ]}]}
        iot = Mock()
        iot.list_thing_principals.return_value = {"principals": []}
        iot.create_certificate_from_csr.return_value = {
            "certificatePem": "dumper certificate", "certificateId": "cert-id",
            "certificateArn": "cert-arn",
        }
        session = Mock()
        session.client.side_effect = {"cloudformation": cloudformation, "iot": iot}.get
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(setup_dumper.boto3, "Session", return_value=session), \
                patch("sys.argv", ["setup_dumper.py", "--csr", "dumper.csr"]):
            previous = os.getcwd()
            try:
                os.chdir(folder)
                Path("dumper.csr").write_text("-----BEGIN CERTIFICATE REQUEST-----\npublic\n")
                setup_dumper.main()
                self.assertEqual(Path("car01-dumper.crt").read_text(), "dumper certificate")
            finally:
                os.chdir(previous)
        iot.attach_thing_principal.assert_called_once_with(thingName="car01-dumper",
                                                    principal="cert-arn")
        iot.attach_policy.assert_called_once_with(policyName="dumper-only", target="cert-arn")


if __name__ == "__main__":
    unittest.main()
