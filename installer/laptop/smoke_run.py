"""CI check: two short, real runs on this computer, the way the app does them.

Uses the MrBayes and IQ-TREE named by DRDILA_MB and DRDILA_IQTREE. The Bayesian run does
ModelFinder first, then 2,000 MrBayes generations, then a second summary with another burn-in.
The maximum likelihood run does ModelFinder and the tree search in IQ-TREE itself, with an
ultrafast bootstrap. Exits non-zero, with the reason, if anything fails.
"""
import json
import sys
import tempfile
from pathlib import Path

from drdila import tree as T
from drdila.client.local import tool
from drdila.server.runner import read_status, resummarise, run_here
from drdila.settings import AnalysisSettings, switch_method


def job_for(aln: Path, s: AnalysisSettings, name: str) -> Path:
    job = Path(tempfile.mkdtemp()) / name
    job.mkdir()
    (job / "alignment.nex").write_bytes(aln.read_bytes())
    (job / "settings.json").write_text(json.dumps(s.to_dict()))
    return job


def maximum_likelihood(aln: Path) -> int:
    """A real IQ-TREE run: the model, the tree search and the bootstrap, as DILAS asks for them."""
    s = AnalysisSettings(outgroup="Lemur_catta", seed=1, ml_nstop=20, ml_alrt=True)
    switch_method(s, "ml")
    job = job_for(aln, s, "smoke-ml")
    state = run_here(job, tool("mb", "DRDILA_MB"), tool("iqtree2", "DRDILA_IQTREE"))
    st = read_status(job)
    print(json.dumps({k: v for k, v in st.items() if k != "log_tail"}, indent=1))
    if state != "done":
        print("\n".join(st.get("log_tail", [])))
        return 1
    trees = sorted(job.glob("drdila*.treefile"))
    if not trees:
        print("no maximum likelihood tree")
        return 1
    text = trees[0].read_text()
    if not T.percent_support(text):
        print("the tree has no support values")
        return 1
    root = T.parse_newick(text, percent=True)
    if not any(n.support is not None and n.alrt is not None for n in root.walk()):
        print("the tree is missing the SH-aLRT values")
        return 1
    print("ok (maximum likelihood):", sorted(p.name for p in job.iterdir()))
    return 0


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
    print("ok (Bayesian):", sorted(p.name for p in job.iterdir()))
    return maximum_likelihood(aln)


if __name__ == "__main__":
    sys.exit(main())
