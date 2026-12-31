"""E3 lab data: the analysis recomputes the lab's own numbers from raw readings."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("e3_analyze", ROOT / "experiments/e3/analyze.py")
e3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e3)

pytestmark = [
    pytest.mark.needs_lab_data,
    pytest.mark.skipif(
        not (e3.DATA / "box_behnken.csv").exists(),
        reason="E3 lab data is local only (data/private/e3/, not in git)",
    ),
]


@pytest.fixture(scope="module")
def data():
    cal = e3.assay_settings()
    return {
        n: e3.compute(e3.read(f), n, cal)
        for n, f in [
            ("bbd", "box_behnken"),
            ("bo", "bo_rounds"),
            ("val", "validation"),
            ("pre", "preliminary"),
        ]
    }


def by_id(rows):
    return {r["run_id"]: r["yield_mg_per_g"] for r in rows}


def test_row_counts(data):
    assert [len(data[k]) for k in ("pre", "bbd", "bo", "val")] == [6, 15, 12, 6]


def test_yields_match_lab_workbook(data):
    # values from P37_E3_Veri_Seti.xlsx (25-26 Dec 2026)
    expected = {
        "BBD-01": 205.724292,
        "BBD-04": 203.723446,
        "BBD-07": 202.850463,
        "BO1-02": 182.586455,
        "BO2-01": 85.233893,
        "BO3-02": 183.368303,
        "VAL-BB-1": 158.109993,
        "VAL-BO-2": 199.667694,
    }
    got = {**by_id(data["bbd"]), **by_id(data["bo"]), **by_id(data["val"])}
    for k, v in expected.items():
        assert got[k] == pytest.approx(v, abs=1e-5), k


def test_validation_means(data):
    bb = [r["yield_mg_per_g"] for r in data["val"] if r["replicate_of"] == "BBD-01"]
    bo = [r["yield_mg_per_g"] for r in data["val"] if r["replicate_of"] == "BO1-02"]
    assert sum(bb) / 3 == pytest.approx(159.513, abs=1e-3)
    assert sum(bo) / 3 == pytest.approx(184.536, abs=1e-3)


def test_engine_flags(data):
    flagged = {r["run_id"] for r in data["bbd"] + data["bo"] if r["flags"]}
    assert flagged == {"BBD-01", "BBD-03", "BBD-04", "BBD-05", "BO2-01"}


def test_figures_are_written(tmp_path, data):
    pytest.importorskip("matplotlib")
    cal = e3.assay_settings()
    val = data["val"]
    bb = [r["yield_mg_per_g"] for r in val if r["replicate_of"] == "BBD-01"]
    bo = [r["yield_mg_per_g"] for r in val if r["replicate_of"] == "BO1-02"]
    s_bb, s_bo = e3.summary_stats(np.array(bb)), e3.summary_stats(np.array(bo))
    welch = stats.ttest_ind(s_bo["values"], s_bb["values"], equal_var=False)
    bbd1 = next(r for r in data["bbd"] if r["run_id"] == "BBD-01")
    bo12 = next(r for r in data["bo"] if r["run_id"] == "BO1-02")

    names = e3.write_figures(
        tmp_path, data["pre"], data["bbd"], data["bo"], val, bbd1, bo12, s_bb, s_bo, welch, cal
    )
    assert len(names) == 3
    for n in names:
        assert (tmp_path / n).stat().st_size > 10_000, n
