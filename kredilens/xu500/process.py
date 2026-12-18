"""Convert matched KAP HTML and PDF into source-checked credit review inputs."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
import re
from lxml import html as lhtml
from jsonschema import ValidationError

from ..kap import ROOT, sha
from ..notes import extract_pages
from ..xu_engine import memo
from ..xu_facts import label,parse
from ..xu_notes import locate
from ..xu_quality import verify,VALIDATOR
from ..xu8 import OUT as PILOT
from .catalog import HOME, encode, save
from .fetch import read,ready,uid_of
from .lock import load

OUT=ROOT/"reports_xu500"
REVIEW=HOME/"review"
DAYS=re.compile(r"Cari Dönem (\d{2}\.\d{2}\.\d{4}) - (\d{2}\.\d{2}\.\d{4})")


def fiscal_range(headers,year,quarter):
    spans=set()
    for s in headers:
        match=DAYS.fullmatch(s)
        if not match:
            continue
        first,last=[datetime.strptime(x,"%d.%m.%Y").date() for x in match.groups()]
        duration=(last.year-first.year)*12+last.month-first.month+1
        if (first.day==1 and (last+timedelta(days=1)).day==1 and duration==3*quarter
                and year in (first.year,last.year)):
            spans.add((first,last))
    if len(spans)!=1:
        raise ValueError("Mali dönem birden fazla veya eksik")
    first,last=spans.pop()
    if f"Cari Dönem {last:%d.%m.%Y}" not in headers:
        raise ValueError("Bilanço tarihi ve faaliyet döneminin sonu farklı")
    return first,last


def make_record(x,name,page):
    doc=lhtml.fromstring(page.decode("utf8"))
    cols=[label(c) for c in doc.xpath('//td[@class="context-header"]//div[contains(@class,"content-tr")]')]
    start,end=fiscal_range(cols,x["year"],x["quarter"])
    return dict(x,name=name,fiscal_start=start.isoformat(),end=end.isoformat())


def analyze(row,name,annual):
    info,page,body=read(row)
    r=make_record(row,name,page)
    meta,facts=parse(page,r)
    meta.update(pdf_url=info["pdf_url"],pdf_sha256=info["pdf_sha256"],
                superseded_ids=[d["id"] for d in r["disclosures"][1:]])
    pages=extract_pages(body,visual=True)
    pdf,notes=locate(pages,meta,r,facts)
    if not notes or not any(k in notes for k in ("audit","maturity","fx","related","collateral","litigation")):
        raise ValueError("Kredi inceleme dipnotu bulunamadı")
    prior=None
    if r["slot"]:
        prev=(date.fromisoformat(meta["period_start"])-timedelta(days=1)).isoformat()
        possible=annual.get((r["ticker"],prev))
        if possible and possible["source"]["published_at"]<meta["published_at"]:
            prior=possible
        else:
            r["unavailable_year_end"]=True
        if not r["fiscal_start"].endswith("-01-01") and "basis" in notes:
            notes["basis"].pop("coefficient",None)
            notes["basis"]["review"]="Özel mali yıl için enflasyon katsayısı teyit edilmedi."
    result=memo(r,meta,facts,pdf,notes,prior)
    verify(result,pages,r,meta,facts,pdf,notes,prior)
    return result


def report_path(uid):
    return OUT/f"{uid}.json"


def load_pilot(row):
    uid=uid_of(row)
    prefix=row["ticker"]+'-'
    for file in PILOT.glob(prefix+'????-??.json'):
        obj=json.loads(file.read_bytes())
        if obj["source"]["kap_disclosure_id"]==uid:
            if (obj["company_ticker"]!=row["ticker"] or obj["slot"]!=row["slot"]
                    or obj["source"]["published_at"]!=row["disclosures"][0]["published_at"]):
                raise ValueError("Pilot kaydı değişmiş")
            VALIDATOR.validate(obj)
            return obj
    raise ValueError("Pilot kaydı eşleşmedi")


class Processor:
    def __init__(self,catalog,check=False):
        self.members={m["ticker"]:m for m in catalog["members"]}
        self.annual={}
        self.dates={}
        self.counts=Counter()
        self.check=check

    def __call__(self,row):
        uid=uid_of(row)
        path=report_path(uid)
        t=row["ticker"]
        try:
            if row["status"]=="pilot":
                obj=load_pilot(row)
            elif row["status"]=="selected" and ready(uid):
                obj=analyze(row,self.members[t]["name"],self.annual)
            else:
                raise ValueError("Bildirim henüz hazır değil")
            key=(t,obj["period_end"])
            if key in self.dates and self.dates[key]!=uid:
                raise ValueError("Dönem tekrarı "+self.dates[key])
            if obj["slot"]==0:
                self.annual[key]=obj
            self.dates[key]=uid
            if self.check or path.is_file():
                if json.loads(path.read_bytes())!=obj:
                    raise RuntimeError(f"{uid} sabit çıktı değişti")
            else:
                save(path,encode(obj))
            self.counts[row["status"]]+=1
        except (ValueError,KeyError,IndexError,ArithmeticError,ValidationError,RuntimeError) as exc:
            if self.check or path.is_file():
                raise
            self.counts["review"]+=1
            save(REVIEW/f"{uid}.json",encode(dict(id=uid,ticker=t,reason=str(exc)[:400],error=type(exc).__name__)))
            print("İnceleme",t,uid,type(exc).__name__,str(exc)[:110],flush=True)


def rebuild(check=False):
    catalog=load()
    task=Processor(catalog,check)
    for r in catalog["records"]:
        if r["status"]=="pilot" or r["status"]=="selected" and ready(uid_of(r)):
            if check and not report_path(uid_of(r)).exists():
                if not (REVIEW/(uid_of(r)+".json")).is_file():
                    raise ValueError(f"{uid_of(r)} işlenmemiş")
                continue
            task(r)
    print(dict(task.counts),flush=True)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    rebuild(p.parse_args().check)
