"""Freeze KAP disclosure versions and company assignments before inspecting outcomes."""
from collections import Counter, defaultdict
from datetime import datetime
import json
import re

from ..kap import IST, KAP, sha
from ..xu_history import eight_periods
from ..xu_sources import ASOF, BASE, INDEX_PDF, INDEX_URL
from ..xu_teacher import split as old_split
from .catalog import HOME, QUARTERS, SEARCH, encode, listings, universe, freeze

LOCK = HOME/"catalog.lock.json"
# Conservative co-assignment, not a declaration of current control or shareholding.
COHORTS = (
    "AGHOL AEFES CCOLA ASUZU ADEL MGROS",
    "KCHOL FROTO TOASO ARCLK TTRAK TUPRS AYGAZ OTKAR MAALT",
    "SAHOL CIMSA AFYON AKCNS KORDS ENJSA TKNSA CRFSA",
    "EREGL ISDMR OYAKC HEKTS", "ALARK ALCAR", "ECILC ECZYT",
    "BRSAN BRYAT", "BTCIM BSOKE", "VESTL VESBE ZOREN", "AHGAZ ENERY",
    "TRALT TRMET", "PETUN PINSU PNSUT DYOBY AYCES",
    "PASEU PAHOL PATEK", "IHLAS IHGZT IHLGM IHAAS", "ODAS CANTE", "TARKM GUBRF",
    "MAGEN NATEN ESEN", "BINHO BINBN", "GESAN EUPWR",
    "NTHOL MERIT", "ULKER PENTA SOKM", "SOKE ULUUN", "INDES DGATE", "ALKA ALKIM",
    "DOHOL GWIND KAREL DITAS", "GLYHO NTGAZ",
    "KLSER KLKIM", "IEYHO CEMAS NIBAS", "CATES TRENJ AYDEM",
    "BMSCH BMSTL", "LYDHO LYDYE", "CVKMD VSNMD", "BIENY QUAGR",
)
# Historical validation and test issuers stay outside all three new evaluation cohorts.
def assignments(members):
    groups = {}
    for line in COHORTS:
        for t in line.split():
            if t in groups:
                raise ValueError(f"Çifte grup {t}")
            groups[t] = line.split()[0]
    legacy = {m["ticker"] for m in members if m["pilot"] and not m["exclusion"]}
    known = {groups.get(t,t) for t in legacy}
    result = {}
    for m in members:
        t=m["ticker"]
        g=groups.get(t,t)
        bucket=int(sha(("KrediLens-XU500-v2/"+g).encode())[:8],16)%100
        if m["exclusion"]:
            part="excluded"
        elif t in legacy and old_split(t)!="train":
            part="legacy_eval"
        elif g in known:
            part="train"
        else:
            part="test" if bucket<10 else "validation" if bucket<20 else "train"
        result[t]=dict(group=g,split=part)
    return result


def choose(items):
    if not items:
        return "missing",[]
    rows=sorted(items,key=lambda x:(x["published_at"],int(x["id"])),reverse=True)
    active = [x for x in rows if x["changed"] in (None,"DUZENLENEN")]
    if (len(active)!=1 or rows[0]!=active[0] or
        (len(rows)>1 and (active[0]["changed"]!="DUZENLENEN" or
                          any(x["changed"]!="DUZELTILEN" for x in rows[1:])))):
        return "ambiguous",rows
    return "selected",rows


def index_rows():
    versions=defaultdict(list)
    activities=defaultdict(list)
    sources={}
    seen={}
    for path,batch,rows in listings():
        sources[path.name]=sha(path.read_bytes())
        codes={m["ticker"] for m in batch}
        for x in rows:
            if x.get("disclosureClass")!="FR" or not x.get("stockCodes"):
                continue
            hits=codes.intersection(s.strip() for s in x["stockCodes"].split(","))
            if not hits:
                continue
            if len(hits)!=1:
                raise ValueError("Bildirim şirketi belirsiz")
            t=next(iter(hits))
            when=datetime.strptime(x["publishDate"],"%d.%m.%Y %H:%M:%S").replace(tzinfo=IST)
            if not "2025-01-01"<=when.date().isoformat()<=ASOF:
                raise ValueError(f"{t} zaman sınırı")
            key=(t,x["year"],x["period"])
            if key[1:] not in QUARTERS:
                continue
            uid=str(x["disclosureIndex"])
            if not re.fullmatch(r"\d{7}",uid):
                raise ValueError("Bildirim kimliği hatalı")
            if uid in seen:
                if seen[uid]!=key:
                    raise ValueError(f"Farklı dönemlerde aynı kimlik {uid}")
                continue
            seen[uid]=key
            d=dict(id=uid,published_at=when.isoformat(),changed=x["modifyStatus"])
            if x["subject"]=="Finansal Rapor":
                versions[key].append(d)
            elif (x["subject"] or "").startswith(("Faaliyet Raporu (","Entegre Rapor")):
                activities[key].append(d)
    return versions,activities,sources


def create():
    members=list(universe())
    parts=assignments(members)
    versions,activities,sources=index_rows()
    old={r["disclosures"][0]["id"]:r for r in eight_periods() if not r["exclusion"]}
    records=[]
    for m in members:
        t=m["ticker"]
        m.update(parts[t])
        for year,period in QUARTERS:
            key=(t,year,period)
            status,docs=choose(versions[key])
            if m["exclusion"]:
                status="excluded"
            elif status=="selected" and docs[0]["id"] in old:
                status="pilot"
            elif m["pilot"]:
                status="pilot_drift"
            row=dict(ticker=t,year=year,quarter=period,slot=period%4,split=m["split"],status=status,
                     disclosures=docs,activities=activities[key])
            if status in ("selected","pilot"):
                row["url"]=KAP+docs[0]["id"]
            records.append(row)
    ids=[r["disclosures"][0]["id"] for r in records if r["status"] in ("pilot","selected")]
    if len(ids)!=len(set(ids)) or len(records)!=4000:
        raise ValueError("Benzersiz dönem hatası")
    catalog=dict(as_of=ASOF,index=INDEX_URL,pdf=INDEX_PDF,search=SEARCH,
                 index_sha256=sha((BASE/"endeksler.pdf").read_bytes()),
                 html_sha256=sha((BASE/"endeksler.html").read_bytes()),
                 lists=sources,members=members,records=records)
    freeze(LOCK,encode(catalog))
    freeze(HOME/"catalog.sha256",(sha(LOCK.read_bytes())+"\n").encode())
    return catalog


def load():
    data=LOCK.read_bytes()
    if sha(data)!=(HOME/"catalog.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Katalog özeti uyuşmuyor")
    return json.loads(data)


if __name__=="__main__":
    c=create()
    print("Şirket",Counter(m["split"] for m in c["members"]))
    print("Dönem",Counter(r["status"] for r in c["records"]))
    print("Ayrım",Counter(r["split"] for r in c["records"] if r["status"] in ("pilot","selected")))
    print("Faaliyet belgeli",sum(bool(r["activities"]) for r in c["records"] if r["status"] in ("pilot","selected")))
