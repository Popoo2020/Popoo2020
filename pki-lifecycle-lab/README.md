# PKI lifecycle lab

What happens if a replacement TLS certificate fails validation? This local Python exercise keeps the original certificate active and revokes the failed candidate. A separate success path shows OpenSSL accepting the new certificate and rejecting the superseded one.

[Example inventory](example.json) · [Test results](tests.txt) · [Implementation](lab.py) · [Test cases](test_lab.py)

## Run locally

Tested on Linux with Python 3.12.16, cryptography 50.0.0 and the OpenSSL 3.5.10 CLI. Run these commands in this directory with OpenSSL on PATH.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python lab.py
```

The demo prints JSON to standard output. Serial numbers and validity dates change each run. After dependency installation the lab runs offline. It needs no administrator privileges or cloud account.

## Review a renewal

1. Compare the first inventory entry in the before and after arrays. The demo issues a ten-day server certificate for station.factory.test. The renewal flag turns on at 30 days remaining.
2. Follow the new serial number. The replacement uses a fresh key pair and a 90-day lifetime. OpenSSL checks the issuer, TLS server purpose, hostname, time and signed certificate revocation list (CRL).
3. After successful validation, the CA marks the original serial as superseded. The demo verifies the replacement again and checks that OpenSSL rejects the old serial specifically as revoked.
4. Run `python -m unittest -v test_lab.Lifecycle.test_failure_retains_original` to inject a verifier outage. The test checks both inventory entries and independently verifies the original with OpenSSL.

## Scope and limits

| Profile | Extended key usage | Exercise |
| --- | --- | --- |
| TLS server | serverAuth | DNS name, renewal, revocation and verification |
| Device and user | clientAuth | Separate inventory labels with the same client purpose |
| Code signing | codeSigning | Issuance and rejection for TLS server use |

The lab generates real X.509 certificates with an ephemeral, self-signed CA. It discards endpoint private keys immediately. Only public certificates and CRLs enter temporary files. No system trust settings change. The scenario uses synthetic identities and a reserved test hostname.

This is a single-process demonstration. It does not deploy certificates, sign firmware, verify possession of endpoint keys or persist a CA database. A live rollout would also require protected keys, enrollment authorization, durable audit records, monitoring, and confirmation of successful deployment before retiring the old certificate. The 30-day threshold and 90-day lifetime are example policies.

## References

- [Python cryptography X.509 tutorial](https://cryptography.io/en/latest/x509/tutorial/)
- [OpenSSL verify](https://docs.openssl.org/3.5/man1/openssl-verify/)
