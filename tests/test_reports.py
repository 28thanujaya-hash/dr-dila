"""Error reports go to a private GitHub repo, never with sequences."""
import io
import json

import pytest

from drdila import reports
from drdila.reports import AutoReporter, ReportConfig, ReportError, file_issue, scrub

CFG = ReportConfig("owner/dr-dila-reports", "github_pat_x")


def test_scrub_removes_sequence_lines():
    out = scrub("Error: bad model\nHomo  ACGTACGTACGTACGTACGTACGTACGTACGTAC\nlnL -5700.1")
    assert "ACGTACGT" not in out and "bad model" in out and "lnL -5700.1" in out


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_file_issue_posts_to_private_repo():
    sent = {}

    def opener(req, timeout):
        if req.get_method() == "GET":
            return FakeResp(b'{"private": true}')
        sent["url"], sent["auth"], sent["data"] = req.full_url, req.headers["Authorization"], json.loads(req.data)
        return FakeResp(b'{"html_url": "https://github.com/owner/dr-dila-reports/issues/1"}')
    url = file_issue("Laptop: error", "boom\nX " + "ACGT" * 20, ["laptop"], CFG, opener)
    assert url.endswith("/issues/1") and sent["url"].endswith("/repos/owner/dr-dila-reports/issues")
    assert sent["auth"] == "Bearer github_pat_x" and "ACGTACGT" not in sent["data"]["body"]


def test_not_set_up():
    with pytest.raises(ReportError):
        file_issue("t", "b", [], ReportConfig())


def test_gpu_computer_reports_automatically(tmp_path):
    sent, online = [], {"up": False}

    def send(title, body, labels, cfg):
        if not online["up"]:
            raise ReportError("offline")
        sent.append((title, body, labels))
    r = AutoReporter(tmp_path, every=0, cfg=CFG, send=send)
    r.job_failed("job1", {"error": "MrBayes stopped with exit code 3", "log_tail": ["line a", "G " + "ACGT" * 20]})
    assert sent == [] and len(list((tmp_path / "reports-outbox").iterdir())) == 1  # kept while offline
    online["up"] = True
    log = tmp_path / "server.log"
    log.write_text("2026 INFO fine\n2026 ERROR job job2 finished: failed\n")
    r.tick(log)
    titles = [t for t, _, _ in sent]
    assert titles == ["Dr. Dila (GPU computer): run job1 failed", "Dr. Dila (GPU computer): problems in the last hours"]
    assert "ACGTACGT" not in sent[0][1] and "INFO fine" not in sent[1][1]
    r.tick(log)  # nothing new: nothing sent
    assert len(sent) == 2


def test_refuses_a_public_repo():
    def opener(req, timeout):
        assert req.get_method() == "GET", "must not post to a public repo"
        return FakeResp(b'{"private": false}')
    with pytest.raises(ReportError, match="not a private"):
        file_issue("t", "b", [], CFG, opener)
