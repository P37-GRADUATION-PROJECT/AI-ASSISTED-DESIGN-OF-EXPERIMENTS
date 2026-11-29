"""Interface languages: every label has a Turkish text, and run-time messages translate."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.campaigns import KINDS
from app.i18n import TR, message, translator
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"
EXAMPLE = "experiments/e3/case_study.example.toml"


def test_every_template_label_has_a_turkish_text():
    used = set()
    for path in TEMPLATES.glob("*.html"):
        used |= set(re.findall(r"""_\(\s*"([^"]+)"|_\(\s*'([^']+)'""", path.read_text()))
    labels = {a or b for a, b in used}
    labels |= set(KINDS.values()) | {"centre", "factorial", "axial", "edge", "bo", "bo-initial"}
    labels |= {"bo-warm", "max", "min", "single", "desirability", "info", "check", "error"}
    missing = sorted(labels - TR.keys())
    assert not missing, f"no Turkish text for: {missing}"


def test_placeholders_match_between_languages():
    for en, tr in TR.items():
        assert set(re.findall(r"\{(\w+)\}", en)) == set(re.findall(r"\{(\w+)\}", tr)), en


def test_translator_fills_placeholders():
    assert translator("tr")("Plan round {n}", n=3) == "3. turu planla"
    assert translator("en")("Plan round {n}", n=3) == "Plan round 3"
    assert translator("tr")("not in the catalog") == "not in the catalog"


@pytest.mark.parametrize(
    ("en", "tr"),
    [
        ("design made: 15 runs from 0 results", "tasarım oluşturuldu: 15 koşu"),
        ("round 2 planned: 4 runs from 4 results", "2. tur planlandı: 4 sonuçtan 4 koşu"),
        (
            "round 1 sheet uploaded: 3 of 4 measured, not saved yet",
            "1. tur çizelgesi yüklendi: 4 koşudan 3 tanesi ölçülmüş, henüz kaydedilmedi",
        ),
        ("BO1-01: time = 21 is outside 5-20", "BO1-01: time = 21, 5-20 aralığının dışında"),
        ("no result for BO1-03, BO1-04", "sonuç yok: BO1-03, BO1-04"),
        (
            "refused: Upload its sheet first",  # no pattern for the inner text: kept in English
            "reddedildi: Upload its sheet first",
        ),
        (
            "refused: The classical design is a single round and it is already issued.",
            "reddedildi: Klasik tasarım tek turdur ve zaten oluşturuldu.",
        ),
        (
            "refused: The runs in this sheet do not match round 2. Missing: BO2-01.",
            "reddedildi: Bu çizelgedeki koşular 2. turla uyuşmuyor. Eksik olanlar: BO2-01.",
        ),
        (
            "BBD-02: soluble_protein: absorbance 0.085 is below 0.1: probably diluted too much, "
            "the result is uncertain",
            "BBD-02: soluble_protein: absorbans 0.085, 0.1 değerinin altında: büyük olasılıkla "
            "fazla seyreltilmiş, sonuç belirsiz",
        ),
        (
            "BBD-03: soluble_protein: replicate readings differ by 29% of their mean (limit 15%)",
            "BBD-03: soluble_protein: tekrar okumaları ortalamalarından 29% sapıyor (sınır 15%)",
        ),
        (
            "BBD-04: soluble_protein: dilution factor empty, used the default 10",
            "BBD-04: soluble_protein: seyreltme katsayısı boş, varsayılan 10 kullanıldı",
        ),
        (
            "BBD-05: response is not a number (dilution factor must be at least 1, got 0.5)",
            "BBD-05: yanıt sayı değil (seyreltme katsayısı en az 1 olmalı, girilen 0.5)",
        ),
    ],
)
def test_messages_translate(en, tr):
    assert message(en, "tr") == tr
    assert message(en, "en") == en


def test_several_far_out_values_translate_one_by_one():
    en = (
        "BO1-02: biomass = 70 is too far outside 10-50 (allowed 6-54); check the sheet for a "
        "typing error; BO1-03: time = 40 is too far outside 5-20 (allowed 3.5-21.5); check the "
        "sheet for a typing error."
    )
    tr = message(en, "tr")
    assert tr.count("aralığının çok dışında") == 2
    assert "BO1-02: biomass = 70" in tr and "BO1-03: time = 40" in tr


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("P37_DATA_DIR", str(tmp_path / "campaigns"))
    return TestClient(app)


def test_english_is_the_default(client):
    r = client.get("/")
    assert '<html lang="en">' in r.text
    assert "New campaign…" in r.text


def test_switching_to_turkish_and_back(client):
    r = client.post("/campaigns", data={"name": "BBD", "kind": "classical", "experiment": EXAMPLE})
    cid = str(r.url).split("/c/")[1]
    client.post(f"/c/{cid}/rounds")

    r = client.get(f"/lang/tr?next=/c/{cid}")
    assert str(r.url).endswith(f"/c/{cid}")  # back on the same page
    assert '<html lang="tr">' in r.text
    assert "Yeni seri…" in r.text
    assert "1. tur laboratuvarda" in r.text
    assert "tasarım oluşturuldu: 15 koşu" in r.text  # the log, translated
    assert "Çizelgeyi indir" in r.text
    assert "BBD" in r.text  # names stay as typed

    r = client.get(f"/lang/en?next=/c/{cid}")
    assert "Round 1 at the lab" in r.text


def test_unknown_language_falls_back_to_english(client):
    r = client.get("/lang/xx?next=/")
    assert '<html lang="en">' in r.text


def test_language_switch_only_redirects_inside_the_tool(client):
    r = client.get("/lang/tr?next=https://example.com/", follow_redirects=False)
    assert r.headers["location"] == "/"
    r = client.get("/lang/tr?next=//example.com", follow_redirects=False)
    assert r.headers["location"] == "/"
