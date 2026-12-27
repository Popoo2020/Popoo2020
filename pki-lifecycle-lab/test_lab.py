import subprocess
import unittest
from unittest.mock import patch

from cryptography import x509

from lab import DAY, HOST, PROFILES, Lab, demo, verify


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.old = self.lab.issue('tls', HOST, 10)
        self.serial = self.old.serial_number

    def rejected(self, code, cert, **kwargs):
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            verify(self.lab, cert, **kwargs)
        self.assertIn(f'error {code} at', failure.exception.stderr)

    def test_end_to_end(self):
        report = demo()
        self.assertEqual(len(report['before']), 4)
        self.assertEqual([x['status'] for x in report['after']], ['revoked'] + ['valid'] * 4)

    def test_roles(self):
        for profile, purpose in PROFILES.items():
            cert = self.lab.issue(profile, HOST)
            self.assertEqual(list(cert.extensions.get_extension_for_class(
                x509.ExtendedKeyUsage).value), [purpose])
            self.assertFalse(cert.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign)

    def test_policy(self):
        for args in [('unknown', HOST), ('tls', 'other.test'), ('tls', HOST, 91), ('user', 'a', 0)]:
            with self.assertRaises(ValueError):
                self.lab.issue(*args)

    def test_expiry_boundaries(self):
        cert = self.lab.issue('tls', HOST, 31)
        self.assertEqual(self.lab.status(cert.serial_number), 'valid')
        self.assertEqual(self.lab.status(cert.serial_number, self.lab.now + DAY), 'renew')
        self.assertEqual(self.lab.status(cert.serial_number, cert.not_valid_after_utc), 'expired')

    def test_wrong_hostname(self):
        self.rejected(62, self.old, host='other.test')

    def test_wrong_purpose(self):
        self.rejected(26, self.lab.issue('signing', HOST))

    def test_stale_crl(self):
        self.rejected(12, self.old, at=self.lab.now + 2 * DAY)

    def test_untrusted_issuer(self):
        self.rejected(20, Lab().issue('tls', HOST))

    def test_rotation(self):
        new = self.lab.renew_tls(self.serial)
        self.assertNotEqual(new.serial_number, self.serial)
        self.assertNotEqual(new.public_key(), self.old.public_key())
        self.rejected(23, self.old)
        verify(self.lab, new)

    def test_failure_retains_original(self):
        with patch('lab.verify', side_effect=RuntimeError('test outage')):
            with self.assertRaises(RuntimeError):
                self.lab.renew_tls(self.serial)
        self.assertEqual([r['status'] for r in self.lab.report()], ['renew', 'revoked'])
        verify(self.lab, self.old)

    def test_revoke_guards(self):
        self.lab.revoke(self.serial)
        for serial in [0, self.serial]:
            with self.assertRaises(ValueError):
                self.lab.revoke(serial)

    def test_renewal_guards(self):
        self.lab.revoke(self.serial)
        for cert in [self.old, self.lab.issue('tls', HOST), self.lab.issue('user', 'worker', 5)]:
            with self.assertRaises(ValueError):
                self.lab.renew_tls(cert.serial_number)


if __name__ == '__main__':
    unittest.main()
