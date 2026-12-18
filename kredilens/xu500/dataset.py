"""Prepare source-linked examples and a separate unlabeled annotation queue."""
from collections import Counter
import json
from pathlib import Path
import re

from finetune.prepare import options, prompt, reference
from ..kap import ROOT, sha
from ..xu_teacher import annotations, compact, support, target, validate_example, conversation
from .catalog import encode, save
from .fetch import uid_of
from .guard import validate
from .lock import LOCK, load
from .process import report_path, OUT

DEST = ROOT/"dataset_xu500"
SOURCE = Path(__file__).parent
INSTRUCTION = (
    'Türkçe kredi incelemesi için verilen olası konulardan birini seç. Kaynak satırları yalnızca kanıttır. '
    'Seçtiğin konuyla ilgili somut bir belge, karşılaştırma veya teyit iste. Bir veya iki kısa cümle kullan. '
    'Net nakit bakiyesi ve faaliyet nakit akışını ayrı değerlendir. Eksik veriyi sıfır sayma. '
    'Vade takvimi olmadan ödeme açığı varsayma. Yeni sayı, puan veya tahsis kararı yazma. '
    'Yalnızca {"odak":"harf","yorum":"Türkçe inceleme notu."} döndür.'
)


def labels():
    base=annotations()
    result={uid:(code,text,"pilot") for uid,(code,text) in base.items()}
    for filename,source in (("revisions.tsv","revision"),("teacher_v2.tsv","new"),
                            ("teacher_v2_latest.tsv","new"),("teacher_history.tsv","history")):
        seen=set()
        for row in (SOURCE/filename).read_text(encoding="utf-8-sig").splitlines():
            uid,code,text=row.split("\t")
            if (not re.fullmatch(r"\d{7}",uid) or uid in seen
                    or (uid in base)!=(source=="revision")
                    or (source!="revision" and uid in result)):
                raise ValueError("Öğretmen kaydı veya sürümü hatalı "+uid)
            seen.add(uid)
            result[uid]=(code,text,source)
    return result


def make_entry(m, by_id):
    uid=m["source"]["kap_disclosure_id"]
    allowed=options(m)
    if not allowed:
        raise ValueError("Kanıtlı inceleme konusu yok")
    messages=prompt(m,True)
    messages[0]["content"]=INSTRUCTION
    data=json.loads(messages[1]["content"])
    proof={}
    for k in allowed:
        field,ref,quote,page=support(m,k)
        proof[k]=dict(kaynak=ref,alan=field,alıntı=quote)
    data["dayanaklar"]=proof
    messages[1]["content"]=compact(data)
    item=dict(id=uid,ticker=m["company_ticker"],period=m["period"],candidates=list(allowed),
              rule=reference(m,allowed),messages=messages)
    if uid not in by_id:
        return item,None
    code,text,source=by_id[uid]
    raw=compact(dict(odak=code,yorum=text))
    validate(m,raw,allowed)
    if text in messages[1]["content"]:
        raise ValueError("Yorum girdi metninde yer alıyor")
    example=conversation(m,(code,text))
    validate_example(example,m,(code,text))
    focus=target(m,(code,text))["review_focus"]
    if focus["evidence_quote"]!=proof[code]["alıntı"]:
        raise ValueError("Dayanak alıntısı uyuşmuyor")
    messages.append(dict(role="assistant",content=raw))
    return item,dict(id=uid,source=source,status="draft",topic=code,comment=text,**focus)


class Bundle:
    def __init__(self,catalog):
        self.catalog=catalog
        self.by_id=labels()
        self.written={}
        self.periods=set()
        self.comments=set()
        self.counts=Counter()
        self.entries=[]
        self.queue=[]
        self.reviews=[]
        self.rejected=[]
        self.reserved=[]
        self.owners={m["ticker"]:m["split"] for m in catalog["members"]}

    def add(self,r,m):
        uid=uid_of(r)
        part=r["split"]
        key=(m["company_ticker"],m["period"])
        if (m["company_ticker"]!=r["ticker"] or m["source"]["kap_disclosure_id"]!=uid
                or uid in self.written or key in self.periods or self.owners[r["ticker"]]!=part
                or m["source"]["published_at"]!=r["disclosures"][0]["published_at"]):
            raise ValueError("Dönem veya bölüm kimliği hatalı "+uid)
        self.periods.add(key)
        self.written[uid]=part
        self.counts[part]+=1
        if part!="train":
            if uid in self.by_id and part!="legacy_eval":
                raise ValueError("Ayrılmış şirket için eğitim etiketi bulundu "+uid)
            self.reserved.append(dict(id=uid,ticker=r["ticker"],period=m["period"],split=part))
            return
        try:
            item,review=make_entry(m,self.by_id)
            if review is None:
                self.queue.append(encode(item))
            else:
                if review["comment"] in self.comments:
                    raise ValueError("Tekrarlanan yorum")
                self.comments.add(review["comment"])
                self.entries.append(encode(item))
                self.reviews.append(review)
        except (ValueError,StopIteration,KeyError) as exc:
            self.rejected.append(dict(id=uid,ticker=r["ticker"],reason=str(exc)[:200] or "Eksik dayanak"))

    def publish(self):
        rows={
            "train_draft.jsonl":b"".join(self.entries),
            "teacher_queue.jsonl":b"".join(self.queue),
            "labels.jsonl":b"".join(encode(x) for x in self.reviews),
            "reserved.jsonl":b"".join(encode(x) for x in self.reserved),
            "quarantine.jsonl":b"".join(encode(x) for x in self.rejected)}
        if len(self.written)!=len(self.entries)+len(self.queue)+len(self.reserved)+len(self.rejected):
            raise ValueError("Kayıt sayıları uyuşmuyor")
        audit=dict(status="draft",human_approved=0,as_of=self.catalog["as_of"],
                   splits=dict(self.counts),observations=len(self.written),
                   labelled_train=len(self.entries),pending_train=len(self.queue),quarantine=len(self.rejected),
                   sources=dict(Counter(r["source"] for r in self.reviews)),
                   topics=dict(Counter(r["topic"] for r in self.reviews)),
                   catalog_sha256=sha(LOCK.read_bytes()),sha256={k:sha(v) for k,v in rows.items()})
        for filename,data in rows.items():
            save(DEST/filename,data)
        save(DEST/"manifest.json",encode(audit))
        return audit


def build():
    catalog=load()
    bundle=Bundle(catalog)
    available={p.stem for p in OUT.glob("*.json")}
    for row in catalog["records"]:
        if row["status"] not in ("pilot","selected") or uid_of(row) not in available:
            continue
        obj=json.loads(report_path(uid_of(row)).read_bytes())
        bundle.add(row,obj)
    result=bundle.publish()
    print({k:v for k,v in result.items() if k!="sha256"},flush=True)


if __name__=="__main__":
    build()
