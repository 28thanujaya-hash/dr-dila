"""The Connect screen's checks, in order, with a plain fix for each."""
import json
import time

from drdila.client.connection import Config
from drdila.client.pairing import check

from test_client import FAKES

TS = str(FAKES / "tailscale")


def cfg():
    return Config(ssh=str(FAKES / "ssh"), scp=str(FAKES / "scp"), timeout=2)


def test_no_tailscale(monkeypatch):
    import drdila.client.pairing as p
    monkeypatch.setattr(p, "tailscale_cli", lambda: None)
    r = check(cfg())
    assert not r.ok and r.steps[0].fix == "install"


def test_signed_out(monkeypatch):
    monkeypatch.setenv("FAKE_TS", "signedout")
    r = check(cfg(), cli=TS)
    assert [s.ok for s in r.steps] == [True, False, False, False] and r.steps[1].fix == "signin"


def test_gpu_computer_missing_or_off(monkeypatch):
    monkeypatch.setenv("FAKE_TS", "nopeer")
    assert "No computer called 'gpu-pc'" in check(cfg(), cli=TS).steps[2].detail
    monkeypatch.setenv("FAKE_TS", "offline")
    r = check(cfg(), cli=TS)
    assert r.steps[2].fix == "switch_on" and r.host == "gpu-pc.tail1234.ts.net"


def test_service_not_running_then_linked(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_TS", "online")
    monkeypatch.setenv("FAKE_HOME", str(tmp_path))
    r = check(cfg(), cli=TS)
    assert [s.ok for s in r.steps] == [True, True, True, False]
    (tmp_path / "drdila-jobs").mkdir()
    (tmp_path / "drdila-jobs" / "server.json").write_text(json.dumps({"alive": time.time()}))
    r = check(cfg(), cli=TS)
    assert r.ok and r.host == "gpu-pc.tail1234.ts.net"


def test_local_reason(monkeypatch):
    from drdila.client.pairing import NO_TAILSCALE, SIGNED_OUT, local_reason
    import drdila.client.pairing as p
    monkeypatch.setattr(p, "tailscale_cli", lambda: None)
    assert local_reason() == NO_TAILSCALE
    monkeypatch.setenv("FAKE_TS", "signedout")
    assert local_reason(TS) == SIGNED_OUT
    monkeypatch.setenv("FAKE_TS", "online")
    assert local_reason(TS) is None
