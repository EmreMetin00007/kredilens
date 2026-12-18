"""Bounded, restartable cache of selected KAP financial statements. No model code."""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from ..kap import KAP, RAW, pdf_body, sha
from ..xu_sources import attachments, download, turkish_file
from .catalog import HOME, encode, freeze, save
from .lock import load

CACHE = HOME/"cache"
FAILED = HOME/"fetch_errors"

# Selected from the source page for these exact disclosures only.
REVIEWED = {
    "1514416": "Otto_30.09.2025 Konsolide Finansal Tablolar ve Dipnotları.pdf",
    "1564130": "ERSAN Finansal Tablo ve Dipnotlar 31.12.2025_compressed (1).pdf",
    "1648119": "Bin Ulaşım ve Akıllı Şehir Teknolojileri A.Ş._30.06.2026_Final_İmzalı.pdf",
    "1694163": "DEVA-SPK-TR 30.09.2026 enflasyon.pdf",
    "1692657": "TR_RGY_30.09.2026_Consolidated_TFRS.pdf",
}


class AttachmentReview(ValueError):
    """The page loaded, but the attachment cannot be selected unambiguously."""


def attachment(uid, page):
    links=attachments(page)
    if uid not in REVIEWED:
        # "Report" occurs in both filenames. Require an exact, unique language pair.
        if len(links)==2:
            for url,name in links.items():
                if (name.count("SPK-TR")==1 and name.lower().endswith(".pdf")
                        and name.replace("SPK-TR","SPK-EN") in links.values()):
                    return url
        try:
            return turkish_file(page)
        except ValueError as exc:
            if len(links)==2 and all(n.lower().endswith(".pdf") for n in links.values()):
                names=list(links.values())
                dates=[re.findall(r"(?<!\d)\d{2}\.\d{2}\.\d{4}(?!\d)",n) for n in names]
                words=[set(re.findall(r"[a-z]+",n.lower())) for n in names]
                tr=[i for i,w in enumerate(words) if w & {"tr","turkish"}]
                en=[i for i,w in enumerate(words) if w & {"en","eng","english"}]
                if (len(tr)==len(en)==1 and tr!=en and len(dates[0])==1 and dates[0]==dates[1]):
                    return list(links)[tr[0]]
            raise AttachmentReview(str(exc)) from exc
    matches=[url for url,name in links.items() if name==REVIEWED[uid]]
    if len(matches)!=1:
        raise AttachmentReview("İncelenen ek artık eşleşmiyor")
    return matches[0]


def uid_of(row):
    return row["disclosures"][0]["id"]


def queue(catalog):
    members={m["ticker"]:m for m in catalog["members"]}
    groups=defaultdict(list)
    for row in catalog["records"]:
        if row["status"]=="selected":
            groups[row["ticker"]].append(row)
    def key(t):
        # Complete companies in small units, with evaluation documents fetched but never labelled as train.
        return (len(groups[t])!=8,members[t]["holding"],t)
    for t in sorted(groups,key=key):
        yield from sorted(groups[t],key=lambda r:(r["year"],r["quarter"]))


def ready(uid):
    return (CACHE/f"{uid}.json").is_file()


def acquire(row):
    uid=uid_of(row)
    if row["status"]!="selected" or row["url"]!=KAP+uid:
        raise ValueError("Yalnız kilitli yeni dönemler alınabilir")
    if ready(uid):
        return
    CACHE.mkdir(exist_ok=True,parents=True)
    if shutil.disk_usage(CACHE).free<8*1024**3:
        raise BufferError("Diskte 8 GiB'dan az yer kaldı")
    html=CACHE/f"{uid}.html.gz"
    pdf=CACHE/f"{uid}.pdf"
    with TemporaryDirectory(dir=CACHE) as tmp:
        if html.exists():
            page=gzip.decompress(html.read_bytes())
        else:
            existing=RAW/f"{uid}.html"
            page=existing.read_bytes() if existing.exists() else download(
                row["url"],Path(tmp)/f"{uid}.html",b"financial-header-title")
            save(html,gzip.compress(page,compresslevel=3,mtime=0))
        url=attachment(uid,page)
        if pdf.exists():
            body=pdf_body(pdf.read_bytes())
        else:
            existing=RAW/f"{uid}.pdf"
            raw=existing.read_bytes() if existing.exists() else download(url,Path(tmp)/f"{uid}.pdf",b"%PDF")
            body=pdf_body(raw)
            save(pdf,body)
        freeze(CACHE/f"{uid}.json",encode(dict(id=uid,company=row["ticker"],url=row["url"],pdf_url=url,
                                         html_sha256=sha(page),pdf_sha256=sha(body))))


def read(row):
    uid=uid_of(row)
    record=json.loads((CACHE/f"{uid}.json").read_bytes())
    page=gzip.decompress((CACHE/f"{uid}.html.gz").read_bytes())
    pdf=pdf_body((CACHE/f"{uid}.pdf").read_bytes())
    expected=dict(id=uid,company=row["ticker"],url=KAP+uid,pdf_url=attachment(uid,page),
                  html_sha256=sha(page),pdf_sha256=sha(pdf))
    if record!=expected or row["url"]!=KAP+uid:
        raise ValueError("Kaynak içeriği veya kimliği değişti")
    return record,page,pdf


def run(limit=None, on_success=None):
    counts=Counter()
    consecutive=0
    for row in queue(load()):
        uid=uid_of(row)
        if (HOME/"PAUSE").exists():
            print("Kullanıcı tarafından duraklatıldı",flush=True)
            break
        if ready(uid):
            counts["cached"]+=1
        else:
            if limit is not None and counts["new"]+counts["failed"]>=limit:
                break
            try:
                acquire(row)
                counts["new"]+=1
                consecutive=0
            except (OSError,ValueError) as exc:
                save(FAILED/f"{uid}.json",encode(dict(id=uid,ticker=row["ticker"],error=str(exc)[:360])))
                counts["failed"]+=1
                # An ambiguous PDF is a review item. Keep the network circuit breaker separate.
                consecutive=0 if isinstance(exc,AttachmentReview) else consecutive+1
                print("Kaynak kontrolü",uid,str(exc)[:140],flush=True)
                if consecutive>=5 or getattr(exc,"code",None) in (401,403,429):
                    raise
                continue
            print(row["ticker"],uid,dict(counts),flush=True)
        if on_success:
            on_success(row)
    return counts


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--limit",type=int,required=True)
    limit=parser.parse_args().limit
    if limit<=0:
        parser.error("Pozitif bir sınır gerekli")
    print(run(limit))
