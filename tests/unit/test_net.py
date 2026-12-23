"""Verified-HTTPS helper and reference download behaviour (NET-01).

No network is used: urllib is replaced by fakes.
"""

from __future__ import annotations

import io
import ssl
import urllib.error

import pytest

from tescope.core import net
from tescope.core.reference import store as store_mod


class _Resp(io.BytesIO):
    def __init__(self, data: bytes, length: int | None = None):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data) if length is None else length)}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _cert_error():
    return urllib.error.URLError(ssl.SSLCertVerificationError(
        1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
           "unable to get local issuer certificate"))


def test_every_trust_source_verifies():
    sources = net.trust_sources()
    assert sources, "at least one trust source"
    for label, ctx in sources:
        assert ctx.verify_mode == ssl.CERT_REQUIRED, label
        assert ctx.check_hostname is True, label


def test_both_trust_sources_available_in_this_install():
    labels = [label for label, _ in net.trust_sources()]
    assert any("operating-system" in x for x in labels)
    assert any("certifi" in x for x in labels)


def test_is_cert_failure_distinguishes_errors():
    assert net.is_cert_failure(_cert_error())
    assert not net.is_cert_failure(urllib.error.URLError(OSError("no route")))
    assert not net.is_cert_failure(TimeoutError())


def test_falls_back_to_second_source_only_on_cert_failure(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=None, context=None):
        calls.append(context)
        if len(calls) == 1:
            raise _cert_error()
        return _Resp(b"ok")

    monkeypatch.setattr(net.urllib.request, "urlopen", fake_urlopen)
    rep = net.TrustReport()
    with net.urlopen_verified("https://example.org/x", report=rep) as r:
        assert r.read() == b"ok"
    assert len(calls) == 2
    assert all(c is not None and c.verify_mode == ssl.CERT_REQUIRED for c in calls)
    assert "certifi" in rep.source and len(rep.failed) == 1


def test_non_certificate_errors_are_not_masked(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=None, context=None):
        calls.append(1)
        raise urllib.error.URLError(OSError("connection refused"))

    monkeypatch.setattr(net.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(urllib.error.URLError):
        net.urlopen_verified("https://example.org/x")
    assert len(calls) == 1  # no second trust source for a non-TLS problem


def test_download_cert_failure_fails_fast_with_manual_import_help(monkeypatch, tmp_path):
    n = {"calls": 0}

    def fake(req, timeout=60, report=None):
        n["calls"] += 1
        raise _cert_error()

    monkeypatch.setattr(net, "urlopen_verified", fake)
    dest = tmp_path / "hg38.fa.out.gz"
    with pytest.raises(store_mod.ReferenceError) as ei:
        store_mod._download("https://example.org/hg38.fa.out.gz", dest, backoff=0)
    msg = str(ei.value)
    assert n["calls"] == 1, "a certificate failure is not retried"
    assert "never switched off" in msg
    assert "Import custom" in msg and "tescope reference add" in msg
    assert "https://example.org/hg38.fa.out.gz" in msg
    assert not dest.exists() and not list(tmp_path.glob("*.part"))


def test_download_retries_transient_errors_then_succeeds(monkeypatch, tmp_path):
    n = {"calls": 0}

    def fake(req, timeout=60, report=None):
        n["calls"] += 1
        if n["calls"] < 3:
            raise urllib.error.URLError(OSError("temporary failure"))
        if report is not None:
            report.source = "operating-system trust store"
        return _Resp(b"abcdef")

    monkeypatch.setattr(net, "urlopen_verified", fake)
    dest = tmp_path / "f.gz"
    label = store_mod._download("https://example.org/f.gz", dest, backoff=0)
    assert n["calls"] == 3 and dest.read_bytes() == b"abcdef"
    assert label == "operating-system trust store"


def test_download_rejects_truncated_body(monkeypatch, tmp_path):
    monkeypatch.setattr(net, "urlopen_verified",
                        lambda req, timeout=60, report=None: _Resp(b"abc", length=10))
    dest = tmp_path / "f.gz"
    with pytest.raises(store_mod.ReferenceError, match="incomplete download"):
        store_mod._download("https://example.org/f.gz", dest, retries=2, backoff=0)
    assert not dest.exists()
