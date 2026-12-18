"""Earlier four periods and their union with the original XU050 snapshot."""
from datetime import datetime
from itertools import groupby
import json

from .kap import IST, pdf_body, sha
from .xu_facts import select, parse
from .xu_manifest import financial_hash, validate, load
from .xu_sources import BASE, ASOF, EXCLUDED, INDEX_URL, membership, rawfile, turkish_file

ARCHIVE = BASE/"archive_2025.json"
LOCK = BASE/"history.lock.json"
CALENDAR = ("2024-12-31","2025-03-31","2025-06-30","2025-09-30")
SPECIAL = {"MAVI": ("2025-01-31","2025-04-30","2025-07-31","2025-10-31")}
PERIODS = [(2024,4),(2025,1),(2025,2),(2025,3)]


def historical():
    archive = json.loads(ARCHIVE.read_text(encoding="utf8"))
    if archive["corrections_through"]!=ASOF:
        raise ValueError("Düzeltme tarihi farklı")
    listings = [dict(**x,stockCode=x["stockCodes"],title=x["subject"],isChanged=x["modifyStatus"])
                for x in archive["results"]]
    for member in membership():
        t = member["stockCode"]
        for slot,end in enumerate(SPECIAL.get(t,CALENDAR)):
            versions = select(listings,t,slot,PERIODS)
            yield dict(ticker=t,name=member["title"],slot=slot,end=end,
                       listing_url=archive["source"],exclusion=EXCLUDED.get(t),
                       disclosures=[dict(id=str(x["disclosureIndex"]),changed=x["isChanged"],
                                         published_at=datetime.strptime(x["publishDate"],"%d.%m.%Y %H:%M:%S")
                                         .replace(tzinfo=IST).isoformat()) for x in versions])


def freeze_history():
    """Create the approved list's first content lock from the local public filings."""
    if LOCK.exists():
        raise FileExistsError(LOCK)
    rlist = list(historical())
    for n,r in enumerate(rlist,1):
        if r["exclusion"]:
            continue
        uid = r["disclosures"][0]["id"]
        page = rawfile(uid,"html").read_bytes()
        meta,facts = parse(page,r)
        r.update(pdf_url=turkish_file(page),financial_sha256=financial_hash(meta,facts),
                 pdf_sha256=sha(pdf_body(rawfile(uid,"pdf").read_bytes())))
        if n%10==0:
            print(n,uid,flush=True)
    manifest = dict(as_of=ASOF,index=INDEX_URL,index_sha256=sha((BASE/"endeksler.pdf").read_bytes()),
                    archive_sha256=sha(ARCHIVE.read_bytes()),records=rlist)
    validate(manifest,CALENDAR,SPECIAL)
    with LOCK.open("x",encoding="utf8") as f:
        json.dump(manifest,f,ensure_ascii=False,indent=2)


def eight_periods():
    manifest = json.loads(LOCK.read_text(encoding="utf8"))
    if manifest["archive_sha256"]!=sha(ARCHIVE.read_bytes()):
        raise ValueError("Tarihli bildirim listesi değişti")
    past = validate(manifest,CALENDAR,SPECIAL)
    for r,approved in zip(past,historical(),strict=True):
        if any(r[k]!=v for k,v in approved.items()):
            raise ValueError("Bildirim sürümü kaynak listesiyle uyuşmuyor")
    rows = sorted(past+load(),key=lambda r:(r["ticker"],r["end"]))
    ids = [x["id"] for r in rows for x in r["disclosures"]]
    if len(rows)!=400 or len(ids)!=len(set(ids)):
        raise ValueError("Eksik kayıt veya tekrarlanan bildirim")
    for t,items in groupby(rows,key=lambda r:r["ticker"]):
        if [r["slot"] for r in items]!=list(range(4))*2:
            raise ValueError(f"{t} mali takvim hatası")
    return rows
