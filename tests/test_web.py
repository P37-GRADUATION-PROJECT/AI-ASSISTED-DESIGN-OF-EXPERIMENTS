"""The web workbench's lab loop: create a campaign, issue a sheet, upload results.

Classical-design tests need no BayBE; the BO ones are skipped without it.
"""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app

EXAMPLE = "experiments/e3/case_study.example.toml"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("P37_DATA_DIR", str(tmp_path / "campaigns"))
    return TestClient(app)


def _create(client, name, kind):
    r = client.post("/campaigns", data={"name": name, "kind": kind, "experiment": EXAMPLE})
    assert r.status_code == 200, r.text
    return str(r.url).rstrip("/").split("/c/")[1]


def _filled(client, cid, number, values, applied=None) -> bytes:
    """Download a round's sheet and fill in soluble protein (and applied values)."""
    r = client.get(f"/c/{cid}/rounds/{number}/sheet")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Run sheet"]
    keys = [c.value for c in ws[2]]
    for row, v in zip(range(3, ws.max_row + 1), values, strict=False):
        ws.cell(row=row, column=keys.index("soluble_protein") + 1, value=v)
    for (row, col), v in (applied or {}).items():
        ws.cell(row=row, column=keys.index(col) + 1, value=v)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _upload(client, cid, number, data):
    files = {"sheet": ("filled.xlsx", data, "application/octet-stream")}
    return client.post(f"/c/{cid}/rounds/{number}/upload", files=files)


def test_empty_start_opens_new_campaign_dialog(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "No campaign open" in r.text
    assert "data-open-now" in r.text
    assert EXAMPLE in r.text


def test_unknown_experiment_file_is_refused(client):
    r = client.post("/campaigns", data={"name": "x", "kind": "bo", "experiment": "../secret.toml"})
    assert r.status_code == 400
    assert "Choose one of the listed experiment files" in r.text


def test_classical_campaign_full_loop(client, tmp_path):
    cid = _create(client, "E3 bath, BBD", "classical")
    page = client.get(f"/c/{cid}").text
    assert "Make design" in page
    assert "campaign created from case_study.example.toml" in page

    r = client.post(f"/c/{cid}/rounds")
    assert r.status_code == 200
    assert r.text.count('class="well well--waiting') == 15  # 3-factor BBD, 3 centre points
    assert "Round 1 at the lab" in r.text
    assert "design made: 15 runs" in r.text

    r = _upload(client, cid, 1, _filled(client, cid, 1, [1.0 + i / 20 for i in range(15)]))
    assert "Save results" in r.text
    assert "grid--unsaved" in r.text
    assert "15 of 15 measured, not saved yet" in r.text
    assert "well--measured" not in r.text  # the plate shows saved results only

    r = client.post(f"/c/{cid}/rounds/1/confirm")
    assert "Design complete" in r.text
    assert r.text.count("well--measured") == 15
    assert "round 1 results saved" in r.text
    # a second design cannot be issued
    r = client.post(f"/c/{cid}/rounds")
    assert "refused: The classical design is a single round" in r.text

    # the campaign kept its own copy of the config
    assert (tmp_path / "campaigns" / cid / "config.toml").is_file()


def test_partial_upload_marks_missing_runs(client):
    cid = _create(client, "partial", "classical")
    client.post(f"/c/{cid}/rounds")
    r = _upload(client, cid, 1, _filled(client, cid, 1, [1.2, 1.3]))
    assert "2 of 15 measured" in r.text
    assert "no result for BBD-03" in r.text
    r = client.post(f"/c/{cid}/rounds/1/confirm")
    assert r.text.count("well--pending") == 13
    assert "2/15 measured" in r.text


def test_discard_and_remove_results(client):
    cid = _create(client, "undo", "classical")
    client.post(f"/c/{cid}/rounds")
    _upload(client, cid, 1, _filled(client, cid, 1, [1.0] * 15))
    r = client.post(f"/c/{cid}/rounds/1/discard")
    assert "Round 1 at the lab" in r.text
    assert "round 1 upload discarded" in r.text

    _upload(client, cid, 1, _filled(client, cid, 1, [1.0] * 15))
    client.post(f"/c/{cid}/rounds/1/confirm")
    r = client.post(f"/c/{cid}/rounds/1/remove")
    assert "Round 1 at the lab" in r.text
    assert "round 1 results removed" in r.text


def test_not_a_run_sheet_is_refused_in_the_log(client):
    cid = _create(client, "junk", "classical")
    client.post(f"/c/{cid}/rounds")
    r = _upload(client, cid, 1, b"not an excel file")
    assert "log__error" in r.text
    assert "not a run sheet from this tool" in r.text


def test_applied_value_is_marked_in_the_run_table(client):
    cid = _create(client, "applied", "classical")
    client.post(f"/c/{cid}/rounds")
    data = _filled(client, cid, 1, [1.0] * 15, applied={(3, "time__applied"): 21.0})
    _upload(client, cid, 1, data)
    r = client.post(f"/c/{cid}/rounds/1/confirm")
    assert "well--deviated" in r.text
    assert "is-applied is-outside" in r.text
    assert "time = 21 is outside 5-20" in r.text  # the check went to the log


def test_progress_chart_after_two_results(client):
    cid = _create(client, "chart", "classical")
    client.post(f"/c/{cid}/rounds")
    assert "The chart starts after two results" in client.get(f"/c/{cid}").text
    _upload(client, cid, 1, _filled(client, cid, 1, [1.0 + i / 10 for i in range(15)]))
    r = client.post(f"/c/{cid}/rounds/1/confirm")
    assert 'class="chart__best"' in r.text
    assert r.text.count('class="chart__dot"') == 15


def test_missing_campaign_goes_back_to_start(client):
    r = client.get("/c/nope")
    assert r.status_code == 200
    assert "No campaign open" in r.text


def test_rename_changes_only_the_name(client):
    cid = _create(client, "Typo nmae", "classical")
    client.post(f"/c/{cid}/rounds")
    r = client.post(f"/c/{cid}/rename", data={"name": "BBD bath"})
    assert str(r.url).endswith(f"/c/{cid}")  # same folder, same results
    assert ">BBD bath<" in r.text
    assert "renamed from &#39;Typo nmae&#39; to &#39;BBD bath&#39;" in r.text  # HTML-escaped
    r = client.post(f"/c/{cid}/rename", data={"name": "  "})
    assert r.status_code == 400
    assert "Give the campaign a name" in r.text


def test_delete_empty_campaign_and_restore(client, tmp_path):
    cid = _create(client, "wrong type", "bo")
    r = client.post(f"/c/{cid}/delete")
    assert "No campaign open" in r.text  # it was the only one
    assert not (tmp_path / "campaigns" / cid).exists()
    assert "Deleted campaigns (1)" in r.text
    assert "wrong type" in r.text  # listed in the deleted dialog

    entry = next((tmp_path / "campaigns" / "_deleted").iterdir()).name
    r = client.post(f"/deleted/{entry}/restore")
    assert str(r.url).endswith(f"/c/{cid}")
    assert "campaign restored from the deleted list" in r.text
    assert "Deleted campaigns…" in r.text  # the deleted list is empty again


def test_delete_with_results_needs_the_name(client, tmp_path):
    cid = _create(client, "BBD real", "classical")
    client.post(f"/c/{cid}/rounds")
    _upload(client, cid, 1, _filled(client, cid, 1, [1.0] * 15))
    client.post(f"/c/{cid}/rounds/1/confirm")

    r = client.post(f"/c/{cid}/delete", data={"confirm": "wrong"})
    assert r.status_code == 400
    assert "Type the campaign name" in r.text
    assert (tmp_path / "campaigns" / cid).is_dir()

    client.post(f"/c/{cid}/delete", data={"confirm": "BBD real"})
    assert not (tmp_path / "campaigns" / cid).exists()
    # nothing was erased: the results come back with the campaign
    entry = next((tmp_path / "campaigns" / "_deleted").iterdir()).name
    r = client.post(f"/deleted/{entry}/restore")
    assert r.text.count("well--measured") == 15


def test_restore_does_not_overwrite_a_campaign_with_the_same_id(client):
    first = _create(client, "same", "classical")
    client.post(f"/c/{first}/delete")
    again = _create(client, "same", "classical")
    assert again == first  # the id is free again after deleting
    r = client.get("/")
    entry = r.text.split('action="/deleted/')[1].split("/restore")[0]
    r = client.post(f"/deleted/{entry}/restore")
    assert str(r.url).endswith(f"/c/{first}-2")


def test_restore_unknown_entry_goes_back_to_start(client):
    r = client.post("/deleted/nothing--deleted-20260101T000000/restore")
    assert r.status_code == 200


LOWRY = """
[assay.soluble_protein]
method = "lowry"
slope = 4.6113
intercept = 0.0583
dilution = 10
"""


def test_lowry_absorbances_become_protein_in_the_run_table(client, tmp_path, monkeypatch):
    import app.main

    cfg = tmp_path / "lowry.toml"
    cfg.write_text(Path(EXAMPLE).read_text() + LOWRY)
    monkeypatch.setattr(app.main, "experiment_files", lambda: [str(cfg)])
    r = client.post("/campaigns", data={"name": "L", "kind": "classical", "experiment": str(cfg)})
    cid = str(r.url).split("/c/")[1]
    assert "Lowry: (mean absorbance − 0.0583) / 4.6113 × dilution" in r.text
    client.post(f"/c/{cid}/rounds")

    wb = load_workbook(io.BytesIO(client.get(f"/c/{cid}/rounds/1/sheet").content))
    ws = wb["Run sheet"]
    keys = [c.value for c in ws[2]]
    a1, a2 = keys.index("soluble_protein__abs1") + 1, keys.index("soluble_protein__abs2") + 1
    dil = keys.index("soluble_protein__dilution") + 1
    assert ws.cell(row=3, column=dil).value == 10  # pre-filled default
    for row, (x, y) in enumerate([(0.30, 0.31), (0.08, 0.09), ("0,25", "0,26")], start=3):
        ws.cell(row=row, column=a1, value=x)
        ws.cell(row=row, column=a2, value=y)
    ws.cell(row=5, column=dil).value = None  # emptied by the lab
    out = io.BytesIO()
    wb.save(out)

    r = _upload(client, cid, 1, out.getvalue())
    assert "3 of 15 measured" in r.text
    row = r.text.split('id="row-BBD-01"')[1].split("</tr>")[0]
    assert ">0.53<" in row  # (0.305 - 0.0583) / 4.6113 * 10, shown as g/L
    assert "absorbance 0.085 is below 0.1" in r.text
    assert "dilution factor empty, used the default 10" in r.text
    r = client.post(f"/c/{cid}/rounds/1/confirm")
    assert r.text.count("well--measured") == 3


# ---- Bayesian optimization (needs BayBE) ----


def test_bo_rounds_and_fairness(client, tmp_path):
    pytest.importorskip("baybe")
    cid = _create(client, "E3 bath, BO", "bo")
    r = client.post(f"/c/{cid}/rounds")
    assert "Round 1 at the lab" in r.text
    # the next round needs this round's results first
    assert "Upload its sheet first" in client.post(f"/c/{cid}/rounds").text

    # a classical sheet is refused by the BO campaign
    other = _create(client, "BBD", "classical")
    client.post(f"/c/{other}/rounds")
    r = _upload(client, cid, 1, _filled(client, other, 1, [1.0] * 15))
    assert "classical-design sheet" in r.text

    # a far-out applied value is refused, a slightly-out one kept
    bad = _filled(client, cid, 1, [0.8, 1.3, 1.6, 1.9], applied={(4, "biomass__applied"): 70.0})
    assert "biomass = 70 is too far outside" in _upload(client, cid, 1, bad).text
    ok = _filled(client, cid, 1, [0.8, 1.3, 1.6, 1.9], applied={(3, "time__applied"): 21.0})
    r = _upload(client, cid, 1, ok)
    assert "time = 21 is outside 5-20" in r.text
    client.post(f"/c/{cid}/rounds/1/confirm")

    r = client.post(f"/c/{cid}/rounds")
    assert "Round 2 at the lab" in r.text
    assert "round 2 planned: 4 runs from 4 results" in r.text
    plan = json.loads((tmp_path / "campaigns" / cid / "round-2" / "plan.json").read_text())
    assert plan["n_history"] == 4
    # predictions are kept for later, but the workbench does not show them
    assert "pred_soluble_protein_mean" in plan["runs"][0]
    assert "pred_" not in r.text

    # round 1 can no longer change: round 2 learned from it
    r = _upload(client, cid, 1, ok)
    assert "cannot change any more" in r.text
    # the round-1 sheet uploaded as round 2 is recognised
    r = _upload(client, cid, 2, ok)
    assert "This is the sheet for round 1" in r.text


def test_data_dir_defaults_to_ignored_private_folder(monkeypatch):
    from app.config import REPO_ROOT, get_settings

    monkeypatch.delenv("P37_DATA_DIR", raising=False)
    d = get_settings().data_dir
    assert d == REPO_ROOT / "data" / "private" / "campaigns"
    assert "data/private/" in Path(REPO_ROOT / ".gitignore").read_text()
