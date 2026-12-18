"""Validation for the reproducible baseline only. Free-form teacher prose is not auto-approved."""
import json
from datetime import date

import jsonschema

from .engine import make_memo
from .kap import DATA, pilot, source, sha
from .notes import Report, extract_pages

SCHEMA = json.loads((DATA / "memo.schema.json").read_text(encoding="utf-8"))
jsonschema.Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def verify_memo(memo, pages, meta, facts, pdf, notes, annual):
    VALIDATOR.validate(memo)
    for item in [*memo["pdf_facts"].values(), *memo["notes"].values()]:
        start = item["start_line"] - 1
        rows = item["rows"]
        if pages[item["page"]-1][start:start+len(rows)] != rows:
            raise ValueError("Alıntı kaynak sayfadaki satırlarla eşleşmedi")
        if "raw" in item and item["raw"] not in " ".join(rows).split():
            raise ValueError("Tutar kaynak satırda bulunamadı")
    for flag in memo["red_flags"]:
        field = flag["evidence_ids"][0]
        quote = " ".join(pdf[field]["rows"]) if field in pdf else facts[field]["raw"]
        if flag["evidence_quote"] != quote:
            raise ValueError("Bulgu kanıtı kaynaktan farklı")
    period = date.fromisoformat(memo["period"].replace("/", "-")+"-01")
    expected = make_memo(memo["company_ticker"], period, meta, facts, pdf, notes, annual)
    if expected != memo:
        raise ValueError("Raporun hesapları, metni veya kaynakları yeniden üretilemedi")


def slug(memo):
    return memo["company_ticker"] + "-" + memo["period"].replace("/", "-")


def process(fetch=False, check_dir=None):
    lock = json.loads((DATA / "sources.lock.json").read_text(encoding="utf-8"))
    annual = {}
    results = []
    for t, period, uid in pilot():
        meta, facts, content, digest = source(t, period, uid, fetch)
        if lock.get(uid) != digest:
            raise ValueError(f"{uid} KAP verisi veya PDF değişmiş. Yeni sürüm elle incelenmeli.")
        pages = extract_pages(content)
        document = Report(pages, t, period)
        pdf, notes = document.extract()
        pdf.update(document.crosscheck(facts))
        path_pdf = DATA / "pdf" / f"{uid}.pdf"
        if not check_dir and not path_pdf.exists():
            path_pdf.parent.mkdir(exist_ok=True)
            path_pdf.write_bytes(content)
        if sha(path_pdf.read_bytes()) != meta["pdf_sha256"]:
            raise ValueError(f"{uid} yerel PDF değişmiş")
        prior = annual.get((t, period.year-1)) if period.month != 12 else None
        memo = make_memo(t, period, meta, facts, pdf, notes, prior)
        if check_dir:
            path = check_dir / (slug(memo)+".json")
            saved = json.loads(path.read_text(encoding="utf-8"))
            if (saved["company_ticker"], saved["period"]) != (t, memo["period"]):
                raise ValueError(f"{uid} şirket veya dönem değişti")
            memo = saved
        verify_memo(memo, pages, meta, facts, pdf, notes, prior)
        if period.month == 12:
            annual[t, period.year] = memo
        print(f"{slug(memo)}  KAP {uid}  {len(pages)} sayfa  OK", flush=True)
        results.append(memo)
    if len(results) != len(lock):
        raise ValueError("Pilot kapsamı eksik")
    return results
