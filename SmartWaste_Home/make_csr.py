"""Run on demo PC only. Generate a local private key and a public CSR."""

from pathlib import Path
import urllib.request
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

home = Path.home() / ".smartwaste-car"
home.mkdir(mode=0o700, exist_ok=True)
ca = home / "AmazonRootCA1.pem"
if not ca.exists():
    with urllib.request.urlopen(
        "https://www.amazontrust.com/repository/AmazonRootCA1.pem", timeout=15
    ) as res:
        pem = res.read()
    x509.load_pem_x509_certificate(pem)
    ca.write_bytes(pem)
key = home / "private.key"
csr = home / "car01.csr"
if any((home / n).exists() for n in ("private.key", "car01.csr", "device.crt")):
    raise SystemExit(
        f"Existing car files in {home}. Keep them. No key was overwritten."
    )
k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
req = (
    x509.CertificateSigningRequestBuilder()
    .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "car01")]))
    .sign(k, hashes.SHA256())
)
with key.open("xb") as out:
    key.chmod(0o600)
    out.write(
        k.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
with csr.open("xb") as out:
    out.write(req.public_bytes(serialization.Encoding.PEM))
print("Upload ONLY the public CSR to CloudShell:", csr)
