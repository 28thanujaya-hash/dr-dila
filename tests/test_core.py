import json

import pytest

from drdila import modelfinder, progress
from drdila.mrbayes_block import InvalidSettings, build
from drdila.settings import AnalysisSettings, Calibration, Constraint, Partition, SiteModel
from drdila.validate import ERROR, NOTE, WARNING, blocking, check


def own(**kw):
    s = AnalysisSettings(use_modelfinder=False, outgroup="Mouse")
    for k, v in kw.items():
        setattr(s, k, v)
    return s


# ---------- settings ----------

def test_defaults_match_plan():
    s = AnalysisSettings()
    assert (s.ngen, s.nruns, s.nchains, s.temp) == (1_000_000, 2, 4, 0.1)
    assert (s.stoprule, s.stopval, s.burninfrac) == (True, 0.01, 0.25)
    assert (s.beagle_precision, s.beagle_scaling) == ("single", "dynamic")


def test_round_trip_json():
    s = own(partitions=[Partition("p1", "1-100\\3", SiteModel(dna_model="HKY", rates="gamma"))],
            calibrations=[Calibration("root", "uniform(60,90)")],
            constraints=[Constraint("ingroup", ["A", "B"])], seed=7)
    again = AnalysisSettings.from_dict(json.loads(json.dumps(s.to_dict())))
    assert again == s


def test_from_dict_ignores_unknown_and_fills_missing():
    s = AnalysisSettings.from_dict({"ngen": 5000, "nonsense": 1})
    assert s.ngen == 5000 and s.nruns == 2


def test_changed_from_default():
    assert own(temp=0.2).changed_from_default() == ["outgroup", "use_modelfinder", "temp"]


# ---------- checks ----------

def levels(s):
    return {(i.level, i.field) for i in check(s)}


def test_default_settings_pass():
    assert not blocking(check(own()))


def test_morphology_blocked():
    assert (ERROR, "data_type") in levels(own(data_type="standard"))


def test_stoprule_needs_two_runs():
    assert (ERROR, "stoprule") in levels(own(nruns=1))
    assert (ERROR, "stoprule") not in levels(own(nruns=1, stoprule=False))


def test_ngen_shorter_than_samplefreq():
    assert (ERROR, "ngen") in levels(own(ngen=500, samplefreq=1000))


@pytest.mark.parametrize("n,ok", [(1, False), (2, True), (19, True), (20, False)])
def test_ngammacat_limits(n, ok):
    s = own(model=SiteModel(ngammacat=n))
    assert ((ERROR, "model") not in levels(s)) == ok


@pytest.mark.parametrize("b,ok", [(0.005, False), (0.01, True), (0.5, True), (0.6, False)])
def test_burnin_limits(b, ok):
    assert ((ERROR, "burninfrac") not in levels(own(burninfrac=b))) == ok


def test_clock_without_calibration_is_warning_only():
    s = own(clock=True)
    assert (WARNING, "calibrations") in levels(s) and not blocking(check(s))


def test_gpu_unsafe_rates_rejected():
    assert (ERROR, "model") in levels(own(model=SiteModel(rates="adgamma")))


def test_outgroup_deleted():
    assert (ERROR, "outgroup") in levels(own(delete_taxa=["Mouse"]))


def test_modelfinder_note():
    assert (NOTE, "use_modelfinder") in levels(AnalysisSettings())


# ---------- ModelFinder names ----------

@pytest.mark.parametrize("name,dna,rates,ncat", [
    ("GTR+F+I+G4", "GTR", "invgamma", 4),
    ("HKY+F+G4", "HKY", "gamma", 4),
    ("K2P+I", "K80", "propinv", 4),
    ("JC", "JC", "equal", 4),
    ("SYM+G8", "SYM", "gamma", 8),
    ("GTR+FQ+G4", "SYM", "gamma", 4),
])
def test_modelfinder_dna(name, dna, rates, ncat):
    m = modelfinder.parse(name)
    assert (m.dna_model, m.rates, m.ngammacat) == (dna, rates, ncat)


def test_modelfinder_protein():
    m = modelfinder.parse("JTT+F+I+G4")
    assert (m.protein_model, m.rates, m.protein_empirical_freqs) == ("jones", "invgamma", True)


@pytest.mark.parametrize("name", ["GTR+F+R4", "TIM2+F+G4", "Q.pfam+G4"])
def test_modelfinder_unsupported(name):
    with pytest.raises(ValueError):
        modelfinder.parse(name)


# ---------- MrBayes block ----------

def lines(text):
    return [x.strip() for x in text.splitlines() if x.strip()]


def test_block_basic():
    b = lines(build(own(use_gpu=True), run_name="job1"))
    assert b[0] == "begin mrbayes;" and b[-1] == "end;"
    assert "set usebeagle=yes beagledevice=gpu beagleprecision=single beaglescaling=dynamic;" in b
    assert "outgroup Mouse;" in b
    assert "lset nst=6 rates=invgamma ngammacat=4;" in b
    assert "prset statefreqpr=dirichlet(1,1,1,1);" in b
    assert ("mcmc ngen=1000000 nruns=2 nchains=4 temp=0.1 samplefreq=1000 printfreq=1000 "
            "diagnfreq=5000 checkpoint=yes checkfreq=1000 filename=job1 stoprule=yes stopval=0.01;") in b
    assert "sumt filename=job1 burninfrac=0.25 contype=halfcompat conformat=figtree;" in b


@pytest.mark.parametrize("model,nst,freq", [
    ("JC", "1", "fixed(equal)"), ("F81", "1", "dirichlet(1,1,1,1)"),
    ("K80", "2", "fixed(equal)"), ("HKY", "2", "dirichlet(1,1,1,1)"),
    ("SYM", "6", "fixed(equal)"), ("GTR", "6", "dirichlet(1,1,1,1)"),
])
def test_named_models_set_frequencies(model, nst, freq):
    b = lines(build(own(model=SiteModel(dna_model=model, rates="equal"))))
    assert f"lset nst={nst} rates=equal;" in b and f"prset statefreqpr={freq};" in b


def test_block_partitions():
    s = own(partitions=[Partition("coi1", "1-1540\\3", SiteModel("GTR", rates="invgamma")),
                        Partition("s16", "1541-1820", SiteModel("HKY", rates="gamma"))])
    b = lines(build(s))
    assert "charset coi1 = 1-1540\\3;" in b
    assert "partition drdila = 2: coi1, s16;" in b and "set partition = drdila;" in b
    assert "lset applyto=(2) nst=2 rates=gamma ngammacat=4;" in b
    assert "unlink statefreq=(all) revmat=(all) shape=(all) pinvar=(all) tratio=(all);" in b
    assert "prset applyto=(all) ratepr=variable;" in b


def test_block_protein():
    s = own(data_type="protein", genetic_code="vertmt",
            model=SiteModel(protein_model="lg", rates="gamma", protein_empirical_freqs=True))
    b = lines(build(s))
    assert "prset aamodelpr=fixed(lg);" in b and "prset statefreqpr=fixed(empirical);" in b
    assert "lset code=vertmt;" in b


def test_block_clock_and_constraints():
    s = own(clock=True, clock_model="igr", calibrations=[Calibration("root", "uniform(60,90)")],
            constraints=[Constraint("apes", ["Homo", "Pan"])])
    b = lines(build(s))
    # Automatic clock rate with no alignment to go on: MrBayes's default.
    assert "prset brlenspr=clock:uniform clockvarpr=igr clockratepr=fixed(1.0);" in b
    assert "calibrate root = uniform(60,90);" in b and "prset nodeagepr=calibrated;" in b
    assert "constraint apes = Homo Pan;" in b and "prset topologypr=constraints(apes);" in b


def test_block_seed_start_tree_and_ss():
    s = own(seed=11, swapseed=12, start_tree="user", nperts=2, stepping_stone=True)
    text = build(s, start_tree_newick="((A,B),C);")
    b = lines(text)
    assert text.startswith("begin trees;") and "tree start = ((A,B),C);" in b
    assert "startvals tau=start V=start;" in b
    assert any(x.startswith("ss ") and "starttree=current nperts=2" in x for x in b)
    assert "seed=11 swapseed=12;" in b[3] or any("seed=11 swapseed=12;" in x for x in b)
    assert not any(x.startswith("mcmc ") for x in b)


def test_block_refuses_blocking_settings():
    with pytest.raises(InvalidSettings):
        build(own(data_type="standard"))
    with pytest.raises(InvalidSettings):
        build(own(start_tree="user"))


# ---------- progress ----------

SAMPLE = """\
   Chain results (1000000 generations requested):

          0 -- [-6386.232] (-6382.123) (-6389.001) (-6390.500) * [-6375.891] (-6380.987) (-6381.000) (-6385.100)
       1000 -- [-6000.100] (-6010.000) (-6020.000) (-6030.000) * [-6005.500] (-6011.000) (-6012.000) (-6013.000) -- 0:16:39
       5000 -- (-5800.000) [-5790.250] (-5805.000) (-5810.000) * [-5795.750] (-5801.000) (-5802.000) (-5803.000) -- 0:12:05

      Average standard deviation of split frequencies: 0.048213

      10000 -- [-5700.000] (-5710.000) (-5720.000) (-5730.000) * [-5701.000] (-5711.000) (-5712.000) (-5713.000) -- 0:10:00

      Average standard deviation of split frequencies: 0.009876

      Analysis stopped because convergence diagnostic hit stop value.
"""


def test_progress_parse():
    p = progress.parse_text(SAMPLE)
    assert p.total == 1_000_000 and p.generation == 10_000
    assert p.cold_lnl == [-5700.0, -5701.0]
    assert p.seconds_left == 600
    assert p.asdsf == pytest.approx(0.009876)
    assert [g for g, _ in p.asdsf_history] == [5000, 10000]
    assert p.finished and p.stopped_early
    assert p.fraction == pytest.approx(0.01)


def test_progress_na_and_completion():
    p = progress.parse_text("Average standard deviation of split frequencies: NA (no splits above min. frequency)\n"
                            "   Analysis completed in 2 mins 3 seconds\n")
    assert p.asdsf is None and p.finished and not p.stopped_early


def test_clock_rate_prior_is_checked_and_written():
    from drdila.settings import Calibration
    s = AnalysisSettings(clock=True, calibrations=[Calibration("Mouse", "uniform(60,90)")])
    assert s.clock_rate_prior == "auto" and not any(i.field == "clock_rate_prior" for i in check(s))
    s.clock_rate_prior = "fixed(1.0)"
    assert any(i.field == "clock_rate_prior" and i.level == WARNING for i in check(s))  # fixed at 1 with calibrations
    s.clock_rate_prior = "normal(0.2,0.02)"
    assert not any(i.field == "clock_rate_prior" for i in check(s))
    assert "clockratepr=normal(0.2,0.02)" in build(s)
    s.clock_rate_prior = "normal(0.2)"
    assert any(i.field == "clock_rate_prior" and i.level == ERROR for i in check(s))


def test_stepping_stone_needs_enough_samples_and_never_waits():
    s = AnalysisSettings(stepping_stone=True, ngen=100_000, samplefreq=5000)
    assert any(i.field == "ngen" and i.level == ERROR for i in check(s))
    s.ngen = 1_000_000
    s.samplefreq = 1000
    assert not any(i.field == "ngen" for i in check(s))
    assert "sumss filename=run askmore=no;" in build(s)


def test_automatic_clock_rate_puts_ages_in_calibration_units():
    import math
    from drdila import clockrate
    from drdila.nexus import Alignment
    from drdila.settings import Calibration
    # Two pairs 10% apart within; A2 and B2 differ at 50% of sites: root height is half their JC distance.
    base = "ACGT" * 25
    nxt = {"A": "C", "C": "G", "G": "T", "T": "A"}
    mut = lambda s, i, j: s[:i] + "".join(nxt[c] for c in s[i:j]) + s[j:]  # noqa: E731
    b1 = mut(base, 50, 80)
    a = Alignment(["A1", "A2", "B1", "B2"], [base, mut(base, 0, 10), b1, mut(b1, 90, 100)])
    h = clockrate.root_height(a, "dna")
    assert h == pytest.approx(-0.75 * math.log(1 - 0.5 / 0.75) / 2)
    assert clockrate.root_height(a, "dna") == h  # remembered
    cals = [Calibration("group1", "offsetexponential(55,60)"), Calibration("A1", "fixed(5)")]  # tip is ignored
    r = clockrate.auto_rate(a, "dna", cals)
    assert r == h / 60
    got = clockrate.resolve("auto", a, "dna", cals)
    assert got == f"lognormal({math.log(h / 60):.2f},1.00)"
    assert clockrate.resolve("normal(0.2,0.02)", a, "dna", cals) == "normal(0.2,0.02)"
    assert clockrate.resolve("auto", a, "dna", []) == "fixed(1.0)"
    s = AnalysisSettings(clock=True, calibrations=cals[:1], constraints=[Constraint("group1", ["A1", "A2"])])
    assert f"clockratepr={got};" in build(s, alignment=a)


def test_calibration_ages_are_read():
    from drdila.clockrate import cal_age
    assert cal_age("fixed(10)") == 10 and cal_age("uniform(60,90)") == 75
    assert cal_age("offsetexponential(55,60)") == 60 and cal_age("truncatednormal(10,20,2)") == 20
    assert cal_age("lognormal(30,5)") == 30 and cal_age("offsetgamma(1,40,3)") == 40
    assert cal_age("nonsense") is None and cal_age("uniform(1)") is None


def test_block_on_this_computer_has_no_beagle():
    """Runs on this computer use MrBayes's own CPU code: the Windows build has no BEAGLE."""
    b = lines(build(own(), run_name="job1"))
    assert not any("beagle" in x for x in b)
    b = lines(build(own(seed=7), run_name="job1"))
    assert "set seed=7;" in b and not any("beagle" in x for x in b)
