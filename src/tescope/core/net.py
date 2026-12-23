"""HTTPS access with certificate verification that works in frozen builds.

Python's default TLS context on Windows only sees root certificates that
are *already materialized* in the Windows certificate store; Windows
installs many trusted roots lazily, the first time a native application
needs them. A frozen TEscope therefore failed to verify servers whose
root had never been used on that machine ("unable to get local issuer
certificate") although every browser accepted the same certificate.

Verification is never disabled here. Two verifying trust sources are
tried, in order:

1. ``truststore`` — the operating system's own verifier (Windows
   CryptoAPI incl. on-demand root installation, macOS Security
   framework, the system OpenSSL store on Linux). Honors
   institution-installed CA certificates (TLS-inspecting proxies).
2. ``certifi`` — the Mozilla root bundle shipped inside the
   application, for systems whose own store is incomplete.

Only a certificate-verification failure moves on to the next source;
any other error is returned to the caller unchanged.
"""

from __future__ import annotations

import ssl
import urllib.error
import urllib.request
from collections.abc import Callable

#: (label, factory) pairs; each factory returns a VERIFYING SSLContext
_Factory = Callable[[], ssl.SSLContext]


def _truststore_context() -> ssl.SSLContext:
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _certifi_context() -> ssl.SSLContext:
    import certifi

    return ssl.create_default_context(cafile=certifi.where())


def _default_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def trust_sources() -> list[tuple[str, ssl.SSLContext]]:
    """Available verifying contexts, most authoritative first."""
    out: list[tuple[str, ssl.SSLContext]] = []
    for label, factory in (("operating-system trust store", _truststore_context),
                           ("bundled Mozilla CA bundle (certifi)", _certifi_context)):
        try:
            ctx = factory()
        except Exception:  # noqa: BLE001 - optional component unavailable
            continue
        # invariant: verification stays on for every context we hand out
        if ctx.verify_mode != ssl.CERT_REQUIRED or not ctx.check_hostname:
            continue
        out.append((label, ctx))
    if not out:  # neither optional package importable: Python's default
        out.append(("Python default trust store", _default_context()))
    return out


def is_cert_failure(err: BaseException) -> bool:
    """True when ``err`` (possibly wrapped in URLError) is a TLS
    certificate-verification failure."""
    seen = set()
    while err is not None and id(err) not in seen:
        seen.add(id(err))
        if isinstance(err, ssl.SSLCertVerificationError):
            return True
        if isinstance(err, ssl.SSLError) and "CERTIFICATE_VERIFY_FAILED" in str(err):
            return True
        err = getattr(err, "reason", None) or err.__cause__
        if not isinstance(err, BaseException):
            break
    return False


class TrustReport:
    """Which trust source verified the connection (for provenance)."""

    def __init__(self) -> None:
        self.source: str = ""
        self.failed: list[str] = []


def urlopen_verified(req: urllib.request.Request | str, timeout: float = 60,
                     report: TrustReport | None = None):
    """``urllib.request.urlopen`` with verified TLS (see module doc)."""
    last: BaseException | None = None
    for label, ctx in trust_sources():
        try:
            resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        except urllib.error.URLError as e:
            if is_cert_failure(e):
                last = e
                if report is not None:
                    report.failed.append(label)
                continue
            raise
        except ssl.SSLError as e:
            if is_cert_failure(e):
                last = e
                if report is not None:
                    report.failed.append(label)
                continue
            raise
        if report is not None:
            report.source = label
        return resp
    assert last is not None
    raise last


def describe_network_error(err: BaseException) -> str:
    """One-paragraph, user-facing explanation of a download failure."""
    if is_cert_failure(err):
        return (
            "The server's TLS certificate could not be verified with the "
            "operating-system trust store or with TEscope's bundled CA "
            "bundle. Certificate verification is never switched off. "
            "Typical causes: a TLS-inspecting proxy or security product "
            "whose CA is not installed for this user, or a wrong system "
            "clock."
        )
    return ("The download could not be completed (network unreachable, "
            "blocked, or interrupted).")
