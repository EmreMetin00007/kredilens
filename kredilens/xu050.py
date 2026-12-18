"""Build and verify the fixed four-period XU050 report set."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from itertools import groupby

from .kap import ROOT, pdf_body, sha
from .notes import extract_pages
from .quality import slug
from .xu_engine import memo
from .xu_facts import parse
from .xu_manifest import financial_hash, load
from .xu_notes import locate, archived_period
from .xu_quality import verify
from .xu_sources import BASE, rawfile, get_pdf, html, turkish_file

OUT = ROOT/"reports_xu050"


def fetch(rows):
    for r in rows:
        if r["exclusion"]:
            continue
        uid = r["disclosures"][0]["id"]
        content = html(uid)
        if turkish_file(content)!=r["pdf_url"]:
            raise ValueError(f"{uid} ek bağlantısı değişti")
        if sha(get_pdf(uid,r["pdf_url"]))!=r["pdf_sha256"]:
            raise ValueError(f"{uid} PDF değişti")


def source(r):
    uid = r["disclosures"][0]["id"]
    page = rawfile(uid,"html").read_bytes()
    body = pdf_body(rawfile(uid,"pdf").read_bytes())
    meta, facts = parse(page,r)
    if (turkish_file(page)!=r["pdf_url"] or sha(body)!=r["pdf_sha256"]
            or financial_hash(meta, facts)!=r["financial_sha256"]):
        raise ValueError(f"{uid} KAP veya PDF içeriği değişti. Sürüm incelenmeli.")
    meta.update(pdf_url=r["pdf_url"],pdf_sha256=r["pdf_sha256"],
                superseded_ids=[d["id"] for d in r["disclosures"][1:]])
    return meta,facts,body


def emit(path, content, check):
    if check:
        if not path.is_file() or path.read_bytes()!=content:
            raise ValueError(f"Eksik veya değişmiş çıktı {path}")
        return
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp = path.with_suffix(path.suffix+".part")
    tmp.write_bytes(content)
    tmp.replace(path)


def company(work):
    rows,check,out = work
    results = []
    for r in rows:
        uid = r["disclosures"][0]["id"]
        try:
            meta,facts,body = source(r)
            pages = extract_pages(body,visual=archived_period(r))
            pdf,notes = locate(pages,meta,r,facts)
            prior = results[-r["slot"]] if r["slot"] else None
            m = memo(r,meta,facts,pdf,notes,prior)
            if check:
                m = json.loads((out/(slug(m)+".json")).read_text(encoding="utf8"))
            verify(m,pages,r,meta,facts,pdf,notes,prior)
            emit(BASE/"pdf"/f"{uid}.pdf",body,check)
            results.append(m)
        except Exception as exc:
            raise ValueError(f"{r['ticker']} {r['end']} KAP {uid} · {exc}") from exc
    return results


def process(rows,check,out=OUT,expected=164):
    tasks = [(list(g),check,out) for _,g in groupby(
        (r for r in rows if not r["exclusion"]),key=lambda r:r["ticker"])]
    memos = []
    with ProcessPoolExecutor(max_workers=3) as workers:
        for batch in workers.map(company,tasks):
            memos.extend(batch)
            print(f"{len(memos):3} · {batch[0]['company_ticker']} · doğrulandı",flush=True)
    if len(memos)!=expected or len({slug(m) for m in memos})!=len(memos):
        raise ValueError("Eksik veya yinelenen dönem")
    return memos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--check",action="store_true",help="Ağ erişimi veya yazma olmadan kontrol et")
    options.add_argument("--fetch",action="store_true",help="Eksik KAP dosyalarını bildirime göre indir")
    args = parser.parse_args()
    rows = load()
    if args.fetch:
        fetch(rows)
    memos = process(rows,args.check)
    from .xu_render import outputs
    files = outputs(memos,rows)
    for filename,text in files.items():
        emit(OUT/filename,text.encode("utf8"),args.check)
    print(f"{len(rows)} şirket-dönem · {len(memos)} analiz · {len(files)} dosya")
    print("Son dönem",dict(Counter(m["overall_credit_signal"] for m in memos if m["slot"]==3)))
    print(OUT/"index.html")


if __name__=="__main__":
    main()
