"""Find the GPU computer when "Connect GPU" is switched on.

The link is Tailscale, set up the usual way: both computers sign in to the
same Tailscale account once, and then find each other wherever the laptop is.
The GPU computer's installer names it `gpu-pc`. check() goes through the link
in order; summary() and fix_of() turn the first problem into one sentence and,
when the laptop itself needs something, "install" or "signin", which the app
handles by opening Tailscale's download page or its own sign-in.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field

from .connection import Config, GpuComputer, Unreachable, no_window

GPU_NAME = "gpu-pc"
DOWNLOAD = "https://tailscale.com/download"
ALIVE_SECONDS = 120  # the service writes a heartbeat every few seconds


@dataclass
class Step:
    title: str
    ok: bool = False
    detail: str = ""
    fix: str = ""  # "install", "signin", "switch_on" or "" (nothing the user can do here)


@dataclass
class Result:
    steps: list[Step] = field(default_factory=list)
    host: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.steps) and all(s.ok for s in self.steps)


def tailscale_cli() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
            p = os.path.join(base, "Tailscale", "tailscale.exe")
            if base and os.path.exists(p):
                return p
    if sys.platform == "darwin" and os.path.exists("/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        return "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    return None


def _status(cli: str) -> dict | None:
    try:
        r = subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=15, **no_window())
        return json.loads(r.stdout) if r.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def find_gpu_computer(status: dict, name: str = GPU_NAME) -> dict | None:
    for peer in (status.get("Peer") or {}).values():
        host = (peer.get("HostName") or "").lower()
        dns = (peer.get("DNSName") or "").lower()
        if host == name or dns.split(".")[0] == name:
            return peer
    return None


NO_TAILSCALE = ("The GPU computer can't be reached because Tailscale isn't installed on this laptop. "
                "Turn Connect GPU off and on again to install it.")
SIGNED_OUT = ("The GPU computer can't be reached because Tailscale on this laptop is signed out. "
              "Turn Connect GPU off and on again to sign in.")


def local_reason(cli: str | None = None) -> str | None:
    """If the problem is on this laptop, say so; None means look at the GPU computer."""
    cli = cli or tailscale_cli()
    if not cli:
        return NO_TAILSCALE
    st = _status(cli)
    if not st or st.get("BackendState") != "Running":
        return SIGNED_OUT
    return None


def sign_in(cli: str | None = None) -> None:
    """Start Tailscale's own sign-in (it opens the browser)."""
    cli = cli or tailscale_cli()
    if cli:
        subprocess.Popen([cli, "login"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **no_window())


def check(cfg: Config | None = None, cli: str | None = None, name: str = GPU_NAME) -> Result:
    cfg = cfg or Config.load()
    res = Result()
    s1 = Step("Tailscale is installed on this laptop")
    s2 = Step("This laptop is signed in to Tailscale")
    s3 = Step("The GPU computer is found and switched on")
    s4 = Step("Dr. Dila is running on the GPU computer")
    res.steps = [s1, s2, s3, s4]

    cli = cli or tailscale_cli()
    if not cli:
        s1.detail, s1.fix = "Tailscale isn't installed on this computer.", "install"
        return res
    s1.ok = True
    st = _status(cli)
    if not st or st.get("BackendState") != "Running":
        s2.detail, s2.fix = ("Sign in to Tailscale with the same account the GPU computer uses.", "signin")
        return res
    s2.ok = True
    peer = find_gpu_computer(st, name)
    if not peer:
        s3.detail = (f"No computer called '{name}' in this Tailscale account. Check that the GPU computer's "
                     "installer was run and signed in with the same account.")
        return res
    res.host = (peer.get("DNSName") or "").rstrip(".") or (peer.get("TailscaleIPs") or [name])[0]
    if not peer.get("Online"):
        s3.detail, s3.fix = "The GPU computer is switched off or asleep.", "switch_on"
        return res
    s3.ok = True
    trial = Config(**{**cfg.__dict__, "host": res.host})
    try:
        info = GpuComputer(trial).server_info()
    except Unreachable:
        s4.detail = "The GPU computer is on, but it did not answer. Restarting it usually fixes this."
        return res
    except RuntimeError as e:
        s4.detail = f"The GPU computer answered, but Dr. Dila isn't set up there yet ({e})."
        return res
    if not info or time.time() - float(info.get("alive", 0)) > ALIVE_SECONDS:
        s4.detail = "Dr. Dila's service on the GPU computer isn't running. Restarting the GPU computer starts it."
        return res
    s4.ok = True
    copy_reports_key(GpuComputer(trial))
    return res


def copy_reports_key(gpu: GpuComputer) -> bool:
    """Error reports from the laptop use the same limited key as the GPU computer."""
    from ..reports import ReportConfig
    try:
        r = gpu._ssh("cat .drdila/reports.json 2>/dev/null || true")
        d = json.loads(r.stdout) if r.stdout.strip() else {}
    except (Unreachable, RuntimeError, ValueError):
        return False
    cfg = ReportConfig(d.get("repo", ""), d.get("token", ""))
    if cfg.ready:
        cfg.save()
    return cfg.ready


def summary(res: Result) -> str:
    """The first problem, in one sentence, for the banner."""
    if res.ok:
        return "GPU computer connected."
    bad = next((st for st in res.steps if not st.ok), None)
    return bad.detail if bad and bad.detail else "The GPU computer can't be reached."


def fix_of(res: Result) -> str:
    """'install' or 'signin' when this computer needs Tailscale installed or signed in, else ''."""
    bad = next((st for st in res.steps if not st.ok), None)
    return bad.fix if bad and bad.fix in ("install", "signin") else ""
