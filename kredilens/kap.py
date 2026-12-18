"""Read only the public disclosures in the pilot manifest. No discovery API."""
import csv
import hashlib
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
KAP = "https://www.kap.org.tr/tr/Bildirim/"
IST = timezone(timedelta(hours=3))
FIELDS = {
    "assets": "ifrs-full_Assets",
    "liabilities": "ifrs-full_Liabilities",
    "equity": "ifrs-full_Equity",
    "current_assets": "ifrs-full_CurrentAssets",
    "current_liabilities": "ifrs-full_CurrentLiabilities",
    "cash": "ifrs-full_CashAndCashEquivalents",
    "short": "kap-fr_CurrentBorowings",  # KAP taxonomy spelling
    "due": "kap-fr_CurrentPortionOfNoncurrentBorrowings",
    "long": "ifrs-full_LongtermBorrowings",
    "operating": "ifrs-full_ProfitLossFromOperatingActivities",
    "da": "ifrs-full_AdjustmentsForDepreciationAndAmortisationExpense",
    "cfo": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
    "interest_cf": "ifrs-full_AdjustmentsForInterestExpense",
    "other_income": "ifrs-full_OtherIncome",
    "other_expense": "ifrs-full_OtherExpenseByFunction",
    "related_trade": "kap-fr_CurrentTradeReceivablesDueFromRelaedParties",
    "trade": "ifrs-full_CurrentTradeReceivables",
    "related_other": "kap-fr_OtherCurrentReceivablesDueFromRelatedParties",
    "related_noncurrent": "kap-fr_OtherNoncurrentReceivablesDueFromRelatedParties",
    "related_payable": "kap-fr_CurrentTradePayablesToRelatedParties",
}
EBITDA = {"operating", "da", "other_income", "other_expense"}
REQUIRED = EBITDA | {"assets", "liabilities", "equity", "current_assets", "current_liabilities",
                     "cash", "short", "due", "long", "cfo", "trade", "related_trade"}


def pilot():
    with (DATA / "pilot.csv").open(encoding="utf-8-sig") as f:
        seen = set()
        for row in csv.DictReader(f):
            ticker = row.pop("ticker")
            for period, uid in row.items():
                if not re.fullmatch(r"\d{7}", uid) or uid in seen:
                    raise ValueError(f"Geçersiz veya tekrarlanan bildirim {uid}")
                seen.add(uid)
                yield ticker, date.fromisoformat(period), uid


def pdf_body(content):
    # Some public KAP responses wrap the bytes with a fixed 23-byte tag and size.
    # Match only that exact tag. Never deserialize an arbitrary object.
    if content.startswith(bytes.fromhex("aced0005757200025b42acf317f8060854e00200007870")):
        if int.from_bytes(content[23:27], "big") != len(content)-27:
            raise ValueError("KAP dosya boyutu uyuşmuyor")
        content = content[27:]
    if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-1024:]:
        raise ValueError("Geçerli PDF bekleniyordu")
    return content


def read_source(uid, ext, url, fetch=False):
    path = RAW / f"{uid}.{ext}"
    if not path.exists() and fetch:
        RAW.mkdir(parents=True, exist_ok=True)
        time.sleep(1)
        with urlopen(url, timeout=75) as response:
            content = response.read()
        if ext == "pdf":
            pdf_body(content)
        elif b"ifrs-full_CurrentAssets|" not in content:
            raise ValueError(f"{url} beklenen içerik alınamadı")
        tmp = path.with_suffix(f".{ext}.part")
        tmp.write_bytes(content)
        tmp.replace(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} eksik. Önce --fetch çalıştırın.")
    return path.read_bytes()


def sha(content):
    return hashlib.sha256(content).hexdigest()


def tr_amount(text):
    """KAP TRY thousands, integer only. Reject decimals and damaged grouping."""
    text = text.strip().replace("−", "-")
    if re.fullmatch(r"\([\d.]+\)", text):
        text = "-" + text[1:-1]
    if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:\.\d{3})+)", text):
        raise ValueError(f"Belirsiz sayı {text!r}")
    return int(text.replace(".", ""))


def label(node):
    return " ".join(node.stripped_strings)


def parse_html(content, ticker, period, uid):
    doc = BeautifulSoup(content.decode("utf-8"), "lxml")
    top = label(doc)
    m = re.search(r"\b(\w+) Kapat Gönderim Tarihi ([\d.]+ [\d:]+) Bildirim Tipi FR\b", top)
    if not m or m[1] != ticker:
        raise ValueError(f"{uid} bildirim tipi veya şirket uyuşmuyor")
    published = datetime.strptime(m[2], "%d.%m.%Y %H:%M:%S").replace(tzinfo=IST)
    if published.date() < period:
        raise ValueError("Yayın tarihi dönemden önce")
    headers = {label(c): label(c.find_next_sibling("td")) for c in doc.select(".financial-header-title")}
    if headers.get("Sunum Para Birimi") != "1.000 TL" or headers.get("Finansal Tablo Niteliği") != "Konsolide":
        raise ValueError(f"{uid} para birimi veya konsolidasyon {headers}")
    links = {a["href"] for a in doc.select("a[href]") if re.fullmatch(
        r"https://www\.kap\.org\.tr/tr/api/file/download/[a-f0-9]{32}", a["href"])}
    if len(links) != 1:
        raise ValueError(f"{uid} tek PDF bekleniyordu")
    audit = None
    title = doc.find(string=lambda s: s and s.strip() == "Görüş Türü")
    if title:
        cells = title.find_parent("table").find_all("tr")[-1].find_all("td")
        audit = {"type": label(cells[-2]), "opinion": label(cells[-1])}
        if ticker == "SISE":
            report = top.split("Görüş Türü")[-1].split("Sunum Para Birimi")[0]
            marker = "Görüşümüze göre" if period.month == 12 else "Sınırlı denetimimize"
            start = report.index(marker)
            audit["excerpt"] = report[start:report.index(". ", start)+1]
    meta = dict(kap_disclosure_id=uid, url=KAP + uid, pdf_url=links.pop(),
                published_at=published.isoformat(), currency="TRY", unit_multiplier=1000,
                consolidation="Konsolide", audit=audit, html_sha256=sha(content))
    keys = {v: k for k, v in FIELDS.items()}
    facts = {}
    for table in doc.select("table.financial-table"):
        header = table.select_one(".context-header .content-tr")
        if not header:
            continue
        column = label(header)
        for cell in table.find_all("td", class_="taxonomy-field-name-cell"):
            tag = label(cell).split("|")[0]
            if tag not in keys:
                continue
            name = keys[tag]
            row = cell.parent
            amount = row.find("td", class_="taxonomy-context-value")
            if not amount or not label(amount):
                continue
            end = period.strftime("%d.%m.%Y")
            start = f"01.01.{period.year} - " if name in {
                "operating", "da", "interest_cf", "cfo", "other_income", "other_expense"} else ""
            if column != f"Cari Dönem {start}{end}" or name in facts:
                raise ValueError(f"{uid} {tag} yanlış dönem veya tekrar {column}")
            foot = row.find("td", class_="taxonomy-footnote-cell")
            facts[name] = dict(tag=tag, value=tr_amount(label(amount)), column=column,
                               title=label(row.select_one(".taxonomy-field-title .content-tr")),
                               note=label(foot) if foot else "", raw=label(amount))
            if name in EBITDA and period.month != 12:
                prior = label(table.select(".context-header .content-tr")[1])
                year = period.year - 1
                if prior != f"Önceki Dönem 01.01.{year} - {period:%d.%m}.{year}":
                    raise ValueError(f"{uid} {tag} beklenmeyen karşılaştırma dönemi {prior}")
                prev = label(row.find_all("td", class_="taxonomy-context-value")[1])
                facts[name]["prior_ytd"] = dict(value=tr_amount(prev), column=prior, raw=prev)
    if missing := REQUIRED - facts.keys():
        raise ValueError(f"{uid} zorunlu alanlar eksik {missing}")
    if facts["assets"]["value"] != facts["equity"]["value"] + facts["liabilities"]["value"]:
        raise ValueError(f"{uid} bilanço eşitliği sağlanamadı")
    return meta, facts


def source(ticker, period, uid, fetch=False):
    meta, facts = parse_html(read_source(uid, "html", KAP + uid, fetch), ticker, period, uid)
    pdf = pdf_body(read_source(uid, "pdf", meta["pdf_url"], fetch))
    meta["pdf_sha256"] = sha(pdf)
    # KAP's page includes dynamic markup. Pin the normalized facts and the original PDF.
    stable = {k: v for k, v in meta.items() if k != "html_sha256"}
    fingerprint = sha(json.dumps([ticker, period.isoformat(), stable, facts],
                                  sort_keys=True).encode())
    return meta, facts, pdf, fingerprint
