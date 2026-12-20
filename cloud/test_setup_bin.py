"""Ensure bin02 provisioning never reuses bin01's IoT identity."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import setup_bin


class Bin02SetupTests(unittest.TestCase):
    def test_bin02_uses_own_thing_policy_and_certificate_file(self):
        cloudformation = Mock()
        cloudformation.describe_stacks.return_value = {"Stacks": [{
            "Parameters": [{"ParameterKey": "IotHost", "ParameterValue": "example-ats.iot.ap-southeast-2.amazonaws.com"}],
            "Outputs": [
                {"OutputKey": "ApiUrl", "OutputValue": "https://example.com"},
                {"OutputKey": "ClientId", "OutputValue": "client"},
                {"OutputKey": "bin02Policy", "OutputValue": "bin02-only-policy"},
            ],
        }]}
        iot = Mock()
        iot.list_thing_principals.return_value = {"principals": []}
        iot.create_certificate_from_csr.return_value = {
            "certificatePem": "certificate for bin02",
            "certificateId": "certificate-id",
            "certificateArn": "certificate-arn",
        }
        session = Mock(region_name="ap-southeast-2")
        session.client.side_effect = {"cloudformation": cloudformation, "iot": iot}.get

        with tempfile.TemporaryDirectory() as folder, patch.object(setup_bin.boto3, "Session", return_value=session), \
                patch("sys.argv", ["setup_bin.py", "--device", "bin02", "--csr", "bin02.csr"]):
            previous = os.getcwd()
            try:
                os.chdir(folder)
                Path("bin02.csr").write_text("-----BEGIN CERTIFICATE REQUEST-----\npublic-only\n")
                setup_bin.main()
                self.assertEqual(Path("bin02.crt").read_text(), "certificate for bin02")
                self.assertFalse(Path("device.crt").exists())
            finally:
                os.chdir(previous)

        iot.describe_thing.assert_called_once_with(thingName="bin02")
        iot.attach_thing_principal.assert_called_once_with(thingName="bin02", principal="certificate-arn")
        iot.attach_policy.assert_called_once_with(policyName="bin02-only-policy", target="certificate-arn")


if __name__ == "__main__":
    unittest.main()
