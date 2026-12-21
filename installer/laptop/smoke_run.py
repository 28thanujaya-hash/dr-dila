"""CI check: one short, real run on this computer, the way the app does it.

Uses the MrBayes and IQ-TREE named by DRDILA_MB and DRDILA_IQTREE, ModelFinder
first, then 2,000 MrBayes generations, then a second summary with another burn-in.
Exits non-zero, with the reason, if anything fails.
"""
import json
import sys
import tempfile
from pathlib import Path

from drdila.client.local import tool
from drdila.server.runner import read_status, resummarise, run_here
from drdila.settings import AnalysisSettings


def main() -> int:
    aln = Path(sys.argv[1])
    job = Path(tempfile.mkdtemp()) / "smoke"
    job.mkdir()
    (job / "alignment.nex").write_bytes(aln.read_bytes())
    s = AnalysisSettings(ngen=2000, samplefreq=100, printfreq=500, diagnfreq=1000, checkfreq=1000,
                         stoprule=False, outgroup="Lemur_catta", seed=1)
    (job / "settings.json").write_text(json.dumps(s.to_dict()))
    state = run_here(job, tool("mb", "DRDILA_MB"), tool("iqtree2", "DRDILA_IQTREE"))
    st = read_status(job)
    print(json.dumps({k: v for k, v in st.items() if k != "log_tail"}, indent=1))
    if state != "done":
        print("\n".join(st.get("log_tail", [])))
        return 1
    if not list(job.glob("drdila*.con.tre")):
        print("no consensus tree")
        return 1
    resummarise(job, AnalysisSettings(burninfrac=0.5, outgroup="Lemur_catta"), tool("mb", "DRDILA_MB"))
    print("ok:", sorted(p.name for p in job.iterdir()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
