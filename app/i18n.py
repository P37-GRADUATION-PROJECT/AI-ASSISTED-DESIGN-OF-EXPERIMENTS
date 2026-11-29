"""Interface languages: English (default) and Turkish.

Two kinds of text are translated:

- Interface labels: the English text is the key, ``_("Save results")``;
  placeholders are filled with str.format, ``_("Plan round {n}", n=3)``.
- Messages written at run time (log lines, refusals, checks from reading a
  sheet) are stored in English and translated when shown, by the patterns in
  MESSAGES. A message no pattern matches is shown in English.

Names that come from the experiment file (factor and response names, labels,
units) and run IDs are data, not interface text, so they are never translated.
"""

from __future__ import annotations

import re
from collections.abc import Callable

LANGS = {"en": "English", "tr": "Türkçe"}
DEFAULT = "en"

TR: dict[str, str] = {
    # toolbar and menu
    "Campaign": "Seri",
    "No campaign": "Seri yok",
    "New campaign…": "Yeni seri…",
    "Campaign actions": "Seri işlemleri",
    "Rename…": "Yeniden adlandır…",
    "Delete…": "Sil…",
    "Deleted campaigns": "Silinen seriler",
    "Language": "Dil",
    "Make design": "Tasarımı oluştur",
    "Making design…": "Tasarım oluşturuluyor…",
    "Plan round {n}": "{n}. turu planla",
    "Planning round {n}…": "{n}. tur planlanıyor…",
    "Upload round {n} results first": "Önce {n}. turun sonuçlarını yükleyin",
    "The design is complete": "Tasarım tamamlandı",
    "Round {n} upload not saved": "{n}. tur yüklemesi kaydedilmedi",
    "Round {n} at the lab": "{n}. tur laboratuvarda",
    "Design complete": "Tasarım tamamlandı",
    "{n} results": "{n} sonuç",
    # panes and tabs
    "Runs": "Koşular",
    "Factors": "Faktörler",
    "Responses": "Yanıtlar",
    "Settings": "Ayarlar",
    "Log": "Kayıt",
    "Output": "Çıktı",
    "Plate": "Plaka",
    "Progress": "İlerleme",
    "Maximize pane": "Paneli büyüt",
    "Restore panes": "Panelleri geri al",
    "Upload not saved": "Yükleme kaydedilmedi",
    # runs pane
    "Download sheet": "Çizelgeyi indir",
    "Save results": "Sonuçları kaydet",
    "Discard upload": "Yüklemeyi iptal et",
    "Upload results…": "Sonuçları yükle…",
    "Upload corrected sheet…": "Düzeltilmiş çizelgeyi yükle…",
    "Upload": "Yükle",
    "Remove results": "Sonuçları geri al",
    "Showing the uploaded sheet": "Yüklenen çizelge gösteriliyor",
    "{m}/{n} measured": "{m}/{n} ölçüldü",
    "Run": "Koşu",
    "Point": "Nokta",
    "Notes": "Notlar",
    "planned {v}": "planlanan {v}",
    "No runs yet. {action} starts the campaign.": "Henüz koşu yok. Seriyi “{action}” başlatır.",
    "No campaign open.": "Açık seri yok.",
    # point types
    "centre": "merkez",
    "factorial": "faktöriyel",
    "axial": "eksenel",
    "edge": "kenar",
    "bo": "bo",
    "bo-initial": "bo-başlangıç",
    "bo-warm": "bo-ön bilgi",
    # campaign pane
    "Name": "Ad",
    "Label": "Etiket",
    "Low": "Alt",
    "High": "Üst",
    "Unit": "Birim",
    "Decimals": "Ondalık",
    "Goal": "Amaç",
    "Source": "Kaynak",
    "target": "hedef",
    "measured": "ölçülen",
    "{method}: (mean absorbance − {intercept}) / {slope} × dilution": (
        "{method}: (ortalama absorbans − {intercept}) / {slope} × seyreltme"
    ),
    "max": "en yüksek",
    "min": "en düşük",
    "Type": "Tür",
    "Experiment": "Deney",
    "Design": "Tasarım",
    "{n} centre points": "{n} merkez noktası",
    "Objective": "Amaç fonksiyonu",
    "single": "tek yanıt",
    "desirability": "istenebilirlik",
    "Batch size": "Tur büyüklüğü",
    "Warm start": "Ön bilgi (warm start)",
    "on, {source}": "açık, {source}",
    "off": "kapalı",
    "Seed": "Tohum (seed)",
    "Created": "Oluşturulma",
    "Stored in": "Konum",
    "Bayesian optimization": "Bayesçi optimizasyon",
    "Classical design": "Klasik tasarım",
    # log pane
    "nothing yet": "henüz kayıt yok",
    "info": "bilgi",
    "check": "kontrol",
    "error": "hata",
    # output pane
    "Wells appear once runs are planned.": "Koşular planlanınca kuyucuklar burada görünür.",
    "{label} by run, in the order measured": "Koşulara göre {label}, ölçüm sırasıyla",
    "run": "koşu",
    "best so far": "şimdiye kadarki en iyi",
    "{label} for each measured run and the best so far": (
        "Her ölçülen koşu için {label} ve şimdiye kadarki en iyi"
    ),
    "The chart starts after two results.": "Grafik iki sonuçtan sonra başlar.",
    "best result": "en iyi sonuç",
    # best-result strip
    "Best result": "En iyi sonuç",
    "Best {label}": "En iyi {label}",
    "Show this run": "Bu koşuyu göster",
    "{pct}% better than round 1": "1. turdan %{pct} daha iyi",
    "out of {n} results": "{n} sonuç arasında",
    "No results yet. The best run appears here once a round is saved.": (
        "Henüz sonuç yok. Bir tur kaydedilince en iyi koşu burada görünür."
    ),
    "no result": "sonuç yok",
    "waiting": "bekleniyor",
    "applied differently": "farklı uygulandı",
    # dialogs
    "New campaign": "Yeni seri",
    "Experiment file": "Deney dosyası",
    "The campaign keeps a copy of the file; later edits to it do not change this campaign.": (
        "Seri dosyanın bir kopyasını saklar; dosyada sonradan yapılan değişiklikler bu seriyi "
        "etkilemez."
    ),
    "Cancel": "Vazgeç",
    "Create": "Oluştur",
    "Rename campaign": "Seriyi yeniden adlandır",
    "Only the name changes. Type, experiment file and results stay as they are.": (
        "Yalnızca ad değişir. Tür, deney dosyası ve sonuçlar olduğu gibi kalır."
    ),
    "Rename": "Yeniden adlandır",
    "Delete “{name}”": "“{name}” serisini sil",
    "{rounds} rounds and {results} saved results move to Deleted campaigns, where they can be "
    "restored.": (
        "{rounds} tur ve {results} kayıtlı sonuç Silinen seriler listesine taşınır; oradan geri "
        "getirilebilir."
    ),
    "Type the campaign name to confirm": "Onaylamak için serinin adını yazın",
    "No runs yet. The campaign moves to Deleted campaigns, where it can be restored.": (
        "Henüz koşu yok. Seri Silinen seriler listesine taşınır; oradan geri getirilebilir."
    ),
    "Delete": "Sil",
    "Deleted": "Silinme",
    "Results": "Sonuç",
    "Restore": "Geri getir",
    "No deleted campaigns.": "Silinen seri yok.",
    "Close": "Kapat",
}

# English message pattern -> Turkish template ({1}, {2} ... are the groups).
# Order matters: the first pattern that matches the whole message wins;
# "refused: ..." and "; "-joined lists translate their parts recursively.
MESSAGES: list[tuple[str, str]] = [
    (r"refused: (.+)", "reddedildi: {1}"),
    (r"campaign created from (.+)", "seri {1} dosyasından oluşturuldu"),
    (r"design made: (\d+) runs from (\d+) results", "tasarım oluşturuldu: {1} koşu"),
    (
        r"round (\d+) planned: (\d+) runs from (\d+) results",
        "{1}. tur planlandı: {3} sonuçtan {2} koşu",
    ),
    (
        r"round (\d+) sheet uploaded: (\d+) of (\d+) measured, not saved yet",
        "{1}. tur çizelgesi yüklendi: {3} koşudan {2} tanesi ölçülmüş, henüz kaydedilmedi",
    ),
    (r"round (\d+) results saved", "{1}. tur sonuçları kaydedildi"),
    (r"round (\d+) upload discarded", "{1}. tur yüklemesi iptal edildi"),
    (
        r"round (\d+) results removed \(file kept as a backup\)",
        "{1}. tur sonuçları geri alındı (dosya yedek olarak saklandı)",
    ),
    (r"no result for (.+)", "sonuç yok: {1}"),
    (r"renamed from (.+) to (.+)", "ad değişti: {1} → {2}"),
    (
        r"campaign deleted \(moved to the deleted list\)",
        "seri silindi (silinenler listesine taşındı)",
    ),
    (r"campaign restored from the deleted list", "seri silinenler listesinden geri getirildi"),
    (
        r"(\S+): (\S+) = (\S+) is too far outside (\S+) \(allowed (\S+)\); check the sheet for a "
        r"typing error\.?",
        "{1}: {2} = {3}, {4} aralığının çok dışında (izin verilen {5}); çizelgede yazım hatası "
        "olabilir.",
    ),
    (r"(\S+): (\S+) = (\S+) is outside (\S+)", "{1}: {2} = {3}, {4} aralığının dışında"),
    (r"(\S+): response is not a number \((.+)\)", "{1}: yanıt sayı değil ({2})"),
    (
        r"(\S+): applied (\S+) is not a number \((.+)\); used planned",
        "{1}: uygulanan {2} sayı değil ({3}); planlanan değer kullanıldı",
    ),
    (r"(\S+): cannot derive (\S+) \((\S+) is 0\)", "{1}: {2} hesaplanamadı ({3} sıfır)"),
    # assay checks, "<run>: <response>: <flag>"; the flag itself is matched below
    (
        r"(\S+): (\S+): ((?:dilution factor empty|absorbance |replicate readings|negative "
        r"concentration).+)",
        "{1}: {2}: {3}",
    ),
    (
        r"dilution factor empty, used the default (\S+)",
        "seyreltme katsayısı boş, varsayılan {1} kullanıldı",
    ),
    (
        r"absorbance (\S+) is below (\S+): probably diluted too much, the result is uncertain",
        "absorbans {1}, {2} değerinin altında: büyük olasılıkla fazla seyreltilmiş, sonuç belirsiz",
    ),
    (
        r"absorbance (\S+) is above (\S+): outside the calibration range, dilute more and measure "
        r"again",
        "absorbans {1}, {2} değerinin üstünde: kalibrasyon aralığının dışında, daha çok seyreltip "
        "yeniden ölçün",
    ),
    (
        r"replicate readings differ by (\S+) of their mean \(limit (\S+)\)",
        "tekrar okumaları ortalamalarından {1} sapıyor (sınır {2})",
    ),
    (
        r"negative concentration: absorbance is below the calibration intercept",
        "negatif derişim: absorbans kalibrasyonun kesişim değerinin altında",
    ),
    (
        r"dilution factor must be at least 1, got (\S+)",
        "seyreltme katsayısı en az 1 olmalı, girilen {1}",
    ),
    (r"Give the campaign a name\.", "Seriye bir ad verin."),
    (r"Choose one of the listed experiment files\.", "Listedeki deney dosyalarından birini seçin."),
    (r"The experiment file could not be read: (.+)", "Deney dosyası okunamadı: {1}"),
    (
        r"Round (\d+) has no results yet\. Upload its sheet first, so the next round can learn "
        r"from it\.",
        "{1}. turun henüz sonucu yok. Önce çizelgesini yükleyin; sonraki tur bu sonuçlardan "
        "öğrenir.",
    ),
    (
        r"The classical design is a single round and it is already issued\.",
        "Klasik tasarım tek turdur ve zaten oluşturuldu.",
    ),
    (
        r"This campaign holds classical-design runs; it cannot do BO\.",
        "Bu seride klasik tasarım koşuları var; Bayesçi optimizasyon yapılamaz.",
    ),
    (
        r"Round (\d+) was planned from round (\d+)'s results, so they cannot change any more\.",
        "{1}. tur, {2}. turun sonuçlarından planlandı; bu sonuçlar artık değiştirilemez.",
    ),
    (
        r"Round (\d+) was planned from these results, so they cannot be removed\.",
        "{1}. tur bu sonuçlardan planlandı; sonuçlar geri alınamaz.",
    ),
    (
        r"This file is not a run sheet from this tool, or its first two rows were changed\. "
        r"Upload the sheet downloaded for round (\d+)\. \((.+)\)",
        "Bu dosya bu araçtan indirilmiş bir çizelge değil ya da ilk iki satırı değiştirilmiş. "
        "{1}. tur için indirilen çizelgeyi yükleyin. ({2})",
    ),
    (
        r"This is the sheet for round (\d+), not round (\d+)\. Upload it under round \d+\.",
        "Bu {1}. turun çizelgesi, {2}. turun değil. {1}. turun altına yükleyin.",
    ),
    (
        r"This is a classical-design sheet\. The Bayesian-optimization campaign must not see "
        r"classical results, or the comparison is not fair\.",
        "Bu bir klasik tasarım çizelgesi. Bayesçi optimizasyon serisi klasik sonuçları görmemeli; "
        "yoksa karşılaştırma adil olmaz.",
    ),
    (
        r"The runs in this sheet do not match round (\d+)\.(?: Not in this round: ([^.]+)\.)?"
        r"(?: Missing: ([^.]+)\.)?",
        "Bu çizelgedeki koşular {1}. turla uyuşmuyor.{2?: Bu turda olmayanlar: {2}.}"
        "{3?: Eksik olanlar: {3}.}",
    ),
    (
        r"There is no uploaded sheet waiting for round (\d+)\.",
        "{1}. tur için bekleyen bir yükleme yok.",
    ),
    (r"Type the campaign name '(.+)' to delete it\.", "Silmek için serinin adını yazın: '{1}'."),
    (r"no file chosen", "dosya seçilmedi"),
    (
        r"That campaign is not in the deleted list any more\.",
        "Bu seri artık silinenler listesinde değil.",
    ),
]

_COMPILED = [(re.compile(p), t) for p, t in MESSAGES]
_JOINED = re.compile(r"; (?=\S+: \S+ = )")
_OPTIONAL = re.compile(r"\{(\d+)\?:([^}]*\{\d+\}[^}]*)\}")


def _fill(template: str, m: re.Match, lang: str) -> str:
    def group(i: int) -> str:
        g = m.group(i)
        return message(g, lang) if g else ""

    # {n?:text with {n}} keeps the text only when group n matched
    out = _OPTIONAL.sub(lambda o: o.group(2) if m.group(int(o.group(1))) else "", template)
    return re.sub(r"\{(\d+)\}", lambda o: group(int(o.group(1))), out)


def message(text: str, lang: str) -> str:
    """Translate a run-time message (log line, refusal, check)."""
    if lang == DEFAULT or not text:
        return text
    for pattern, template in _COMPILED:
        m = pattern.fullmatch(text)
        if m:
            return _fill(template, m, lang)
    parts = _JOINED.split(text)
    if len(parts) > 1:  # several checks joined by the engine, each starting "<run>: <factor> ="
        return "; ".join(message(part, lang) for part in parts)
    return text


def translator(lang: str) -> Callable[..., str]:
    """`_` for templates: look up the label, then fill its placeholders."""
    table = TR if lang == "tr" else {}

    def _(text: str, **params: object) -> str:
        out = table.get(text, text)
        return out.format(**params) if params else out

    return _


def pick(requested: str | None) -> str:
    return requested if requested in LANGS else DEFAULT
