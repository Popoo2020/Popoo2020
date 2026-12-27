"""Ephemeral PKI exercise. Only public certificates and CRLs reach temporary files."""
import json
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID as EKU, NameOID

DAY = timedelta(days=1)
HOST = "station.factory.test"
PROFILES = {"tls": EKU.SERVER_AUTH, "device": EKU.CLIENT_AUTH,
            "user": EKU.CLIENT_AUTH, "signing": EKU.CODE_SIGNING}


def name(label):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label)])


def key():
    return ec.generate_private_key(ec.SECP256R1())


def usage(ca):
    return x509.KeyUsage(digital_signature=not ca, content_commitment=False,
                         key_encipherment=False, data_encipherment=False,
                         key_agreement=False, key_cert_sign=ca, crl_sign=ca,
                         encipher_only=False, decipher_only=False)


def builder(label, public, issuer, signer, start, end, ca=False):
    return (x509.CertificateBuilder().subject_name(name(label)).issuer_name(issuer)
            .public_key(public).serial_number(x509.random_serial_number())
            .not_valid_before(start).not_valid_after(end)
            .add_extension(x509.BasicConstraints(ca, 0 if ca else None), critical=True)
            .add_extension(usage(ca), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signer), False))


class Lab:
    def __init__(self):
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.signer = key()
        public = self.signer.public_key()
        label = "Factory Test CA"
        self.root = builder(label, public, name(label), public, self.now - DAY,
                            self.now + 365 * DAY, True).sign(self.signer, hashes.SHA256())
        self.inventory = {}
        self.revoked = {}

    def issue(self, profile, label, days=90):
        if profile not in PROFILES or not 1 <= days <= 90:
            raise ValueError("Invalid purpose or lifetime")
        if profile == "tls" and label != HOST:
            raise ValueError("Unapproved test hostname")
        # No persistent private keys or live endpoints in this exercise.
        public = key().public_key()
        b = builder(label, public, self.root.subject, self.root.public_key(),
                    self.now - timedelta(minutes=1), self.now + days * DAY)
        b = b.add_extension(x509.ExtendedKeyUsage([PROFILES[profile]]), False)
        if profile == "tls":
            b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(label)]), False)
        cert = b.sign(self.signer, hashes.SHA256())
        self.inventory[cert.serial_number] = (profile, label, cert)
        return cert

    def status(self, serial, at=None):
        cert = self.inventory[serial][2]
        if serial in self.revoked:
            return "revoked"
        left = cert.not_valid_after_utc - (at or self.now)
        if left <= timedelta(0):
            return "expired"
        return "renew" if left <= 30 * DAY else "valid"

    def revoke(self, serial, reason=x509.ReasonFlags.superseded):
        if serial not in self.inventory or serial in self.revoked:
            raise ValueError("Unknown or already revoked serial")
        self.revoked[serial] = (x509.RevokedCertificateBuilder().serial_number(serial)
                                .revocation_date(self.now)
                                .add_extension(x509.CRLReason(reason), False).build())

    def crl(self):
        b = (x509.CertificateRevocationListBuilder().issuer_name(self.root.subject)
             .last_update(self.now).next_update(self.now + DAY))
        for entry in self.revoked.values():
            b = b.add_revoked_certificate(entry)
        return b.sign(self.signer, hashes.SHA256())

    def renew_tls(self, serial):
        profile, label, _ = self.inventory[serial]
        if profile != "tls" or self.status(serial) != "renew":
            raise ValueError("Not eligible for automatic TLS renewal")
        replacement = self.issue(profile, label)
        # Keep the existing certificate if replacement validation fails.
        try:
            verify(self, replacement)
        except Exception:
            self.revoke(replacement.serial_number, x509.ReasonFlags.cessation_of_operation)
            raise
        self.revoke(serial)
        return replacement

    def report(self):
        return [dict(profile=p, subject=n, serial=hex(s),
                     expires=c.not_valid_after_utc.isoformat(), status=self.status(s))
                for s, (p, n, c) in self.inventory.items()]


def verify(lab, cert, host=HOST, at=None):
    """Use OpenSSL's TLS server, hostname, time and revocation checks."""
    with tempfile.TemporaryDirectory() as folder:
        for path, obj in [('root.pem', lab.root), ('leaf.pem', cert), ('list.pem', lab.crl())]:
            Path(folder, path).write_bytes(obj.public_bytes(serialization.Encoding.PEM))
        args = ['openssl', 'verify', '-trusted', 'root.pem', '-purpose', 'sslserver',
                '-verify_hostname', host, '-CRLfile', 'list.pem', '-crl_check',
                '-attime', str(int((at or lab.now).timestamp())), 'leaf.pem']
        subprocess.run(args, cwd=folder, capture_output=True, text=True, check=True, timeout=10)


def demo():
    lab = Lab()
    old = lab.issue("tls", HOST, 10)
    for profile, label in [('device', 'sensor-07'), ('user', 'operator-04'),
                           ('signing', 'firmware-build')]:
        lab.issue(profile, label)
    verify(lab, old)
    before = lab.report()
    new = lab.renew_tls(old.serial_number)
    verify(lab, new)
    try:
        verify(lab, old)
    except subprocess.CalledProcessError as error:
        if 'error 23 at' not in error.stderr:
            raise
    else:
        raise RuntimeError("Revoked certificate accepted")
    return dict(before=before, after=lab.report(), openssl={
        'old_before': 'accepted', 'old_after': 'rejected: revoked', 'new_after': 'accepted'})


if __name__ == '__main__':
    print(json.dumps(demo(), indent=2))
