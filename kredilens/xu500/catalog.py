"""Public KAP listings for the frozen XU500 research universe."""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import json
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pymupdf

from ..kap import DATA, IST, KAP, pdf_body, sha
from ..notes import lines
from ..xu_sources import ASOF, BASE, INDEX_URL, INDEX_PDF, records
from ..xu_history import eight_periods

HOME = DATA/"xu500"
API = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
SEARCH = "https://www.kap.org.tr/tr/bildirim-sorgu"
DATES = (("2025-01-01","2025-12-31"), ("2026-01-01",ASOF))
QUARTERS = ((2024,4),(2025,1),(2025,2),(2025,3),(2025,4),(2026,1),(2026,2),(2026,3))
EXCLUSIONS = ("XBANK","XSGRT","XGMYO","XFINK","XAKUR","XYORT","XGSYO")
BATCH = 40


def encode(obj):
    return (json.dumps(obj,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False)+"\n").encode()


def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def freeze(path, data):
    if path.exists():
        if path.read_bytes()!=data:
            raise ValueError(f"Kilit değiştirilemez {path.name}")
    else:
        save(path,data)


def universe():
    content = (BASE/"endeksler.html").read_bytes()
    indices = records(content,'[{"code":"XU100","content":')
    groups = {g["code"].strip():{m["stockCode"] for m in g["content"]} for g in indices}
    members = next(g["content"] for g in indices if g["code"]=="XU500")
    with pymupdf.open(stream=pdf_body((BASE/"endeksler.pdf").read_bytes()),filetype="pdf") as doc:
        if doc.metadata["creationDate"][2:10]!=ASOF.replace("-",""):
            raise ValueError("PDF tarihi uyuşmuyor")
        block = "\n".join(line for pg in range(6,26) for line in lines(doc[pg]))
    codes = re.findall(r"^(\d+) ([A-Z0-9]+) ",block.split("BIST 500\n",1)[1].split("\nBIST LİKİT BANKA",1)[0],re.M)
    if (codes!=[(str(i),m["stockCode"]) for i,m in enumerate(members,1)]
            or len(groups["XU500"])!=500 or len({x["mkkMemberOid"] for x in members})!=500
            or not groups["XU050"]<=groups["XU500"]):
        raise ValueError("KAP HTML ve PDF şirket sırası, sayısı veya kimlikleri farklı")
    for member in members:
        t = member["stockCode"]
        excluded = next((c for c in EXCLUSIONS if t in groups[c]),None)
        if t in groups["XUMAL"] and t not in groups["XHOLD"]:
            excluded = excluded or "XUMAL"
        yield dict(ticker=t, name=member["title"], oid=member["mkkMemberOid"],
                   pilot=t in groups["XU050"], exclusion=excluded, holding=t in groups["XHOLD"],
                   sectors=sorted(c for c in ("XUSIN","XUHIZ","XUTEK","XUMAL") if t in groups[c]))


def payload(batch,start,end):
    return dict(fromDate=start,toDate=end,memberType="",mkkMemberOidList=[m["oid"] for m in batch],
         inactiveMkkMemberOidList=[],disclosureClass="FR",subjectList=[],isLate="",mainSector="",
         sector="",subSector="",marketOid="",index="",bdkReview="",bdkMemberOidList=[],year="",
         term="",ruleType="",period="",fromSrc=False,srcCategory="",disclosureIndexList=[])


def query(data):
    for attempt in range(4):
        time.sleep(2.3)
        try:
            req = Request(API, data=json.dumps(data).encode(),headers={"Content-Type":"application/json",
                          "Accept":"application/json","Referer":SEARCH,"Accept-Encoding":"gzip"})
            with urlopen(req,timeout=65) as resp:
                body=resp.read()
                if resp.headers.get("Content-Encoding")=="gzip":
                    body=gzip.decompress(body)
            rows=json.loads(body)
            if not isinstance(rows,list) or not rows or len(rows)>=1000:
                raise ValueError("Eksik veya sınıra ulaşmış sonuç, daha küçük tarih aralığı gerekli")
            return rows
        except (OSError,HTTPError) as exc:
            if attempt==3 or isinstance(exc,HTTPError) and exc.code<500 and exc.code!=429:
                raise
            delay = 2**(attempt+2)
            if isinstance(exc,HTTPError) and exc.code==429:
                after = exc.headers.get("Retry-After","")
                delay=max(90*(attempt+1),int(after) if after.isdigit() else 0)
            print("Bekleme",delay,flush=True)
            time.sleep(delay)


def listings(fetch=False):
    members=list(universe())
    freeze(HOME/"members.json",encode(members))
    for start,end in DATES:
        for i in range(0,len(members),BATCH):
            batch=members[i:i+BATCH]
            request=payload(batch,start,end)
            path=HOME/"lists"/f"{start[:4]}_{i:03}.json"
            if not path.exists() and fetch:
                result=query(request)
                freeze(path,encode(dict(query=request,source=API,results=result)))
                print(path.name,len(result),flush=True)
            page=json.loads(path.read_bytes())
            if page["query"]!=request or page["source"]!=API:
                raise ValueError("Kaynak sorgu değişti")
            yield path,batch,page["results"]


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--fetch",action="store_true")
    args=parser.parse_args()
    print("Evrendeki şirketler",Counter(m["exclusion"] or "uygun" for m in universe()),flush=True)
    print("Sorgu satırları",sum(len(rows) for _,_,rows in listings(args.fetch)))
