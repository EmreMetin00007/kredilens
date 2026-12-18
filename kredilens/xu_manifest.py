"""A frozen sample, with separate identity and financial-content checks."""
import json
import re
from datetime import datetime
from .kap import pdf_body, sha
from .xu_sources import ASOF, BASE, EXCLUDED, INDEX_URL, membership, rawfile, turkish_file
from .xu_facts import CALENDAR, SPECIAL, universe, parse

MANIFEST = BASE/"manifest.json"


def financial_hash(meta, facts):
    stable = {k:v for k,v in meta.items() if k!="html_sha256"}
    return sha(json.dumps([stable, facts], sort_keys=True, ensure_ascii=False).encode())


def freeze():
    """Build only from reviewed local snapshots. Never replace an existing lock."""
    if MANIFEST.exists():
        raise FileExistsError(MANIFEST)
    for member in membership():
        if not (BASE/"list"/(member["stockCode"]+".html")).is_file():
            raise ValueError("KAP şirket listesi eksik")
    records = list(universe())
    for n, r in enumerate(records,1):
        if r["exclusion"]:
            continue
        uid = r["disclosures"][0]["id"]
        content = rawfile(uid,"html").read_bytes()
        meta, facts = parse(content,r)
        r.update(pdf_url=turkish_file(content), financial_sha256=financial_hash(meta,facts),
                 pdf_sha256=sha(pdf_body(rawfile(uid,"pdf").read_bytes())))
        if n%10==0:
            print(n,uid,flush=True)
    manifest = dict(as_of=ASOF, index=INDEX_URL, index_sha256=sha((BASE/"endeksler.pdf").read_bytes()),
                    records=records)
    validate(manifest)
    with MANIFEST.open("x",encoding="utf8") as f:
        json.dump(manifest,f,ensure_ascii=False,indent=2)


def validate(manifest,calendar=CALENDAR,special=SPECIAL):
    if (manifest["as_of"]!=ASOF or manifest["index"]!=INDEX_URL or
            sha((BASE/"endeksler.pdf").read_bytes())!=manifest["index_sha256"]):
        raise ValueError("Endeks kaynağı değişti")
    expected = [(member["stockCode"],member["title"],s,end)
                for member in membership()
                for s,end in enumerate(special.get(member["stockCode"],calendar))]
    rows = manifest["records"]
    if [(r["ticker"],r["name"],r["slot"],r["end"]) for r in rows] != expected:
        raise ValueError("Endeks üyeleri veya dönemler eksik ya da sırası değişmiş")
    seen = set()
    for r in rows:
        if not r["disclosures"] or r["exclusion"] != EXCLUDED.get(r["ticker"]):
            raise ValueError(f"{r['ticker']} bildirim veya kapsam hatası")
        for d in r["disclosures"]:
            day = datetime.fromisoformat(d["published_at"]).date().isoformat()
            if (not re.fullmatch(r"[0-9]{7}",d["id"]) or d["id"] in seen
                    or not r["end"]<=day<=ASOF):
                raise ValueError(f"Bildirim kimliği veya tarihi geçersiz {d}")
            seen.add(d["id"])
        if r["exclusion"]:
            continue
        versions = [d["changed"] for d in r["disclosures"]]
        if (versions[0] == "DUZELTILEN" or len(versions)>1 and
                versions != ["DUZENLENEN"]+["DUZELTILEN"]*(len(versions)-1)):
            raise ValueError("Geçersiz bildirim sürümü")
        if not re.fullmatch(r"https://www\.kap\.org\.tr/tr/api/file/download/[a-f0-9]{32}",r["pdf_url"]):
            raise ValueError("Geçersiz PDF kaynağı")
    return rows


def load():
    return validate(json.loads(MANIFEST.read_text(encoding="utf8")))
