"""Prepare both experiments from the same verified issuer-period snapshots."""
from collections import Counter
from pathlib import Path
import json
from kredilens.kap import ROOT,sha
from kredilens.xu_teacher import TOPIC,annotations,compact,validate_example,support,split
from kredilens.xu_quality import VALIDATOR
from kredilens.xu8 import OUT,DATASET

HERE = Path(__file__).resolve().parent
SYSTEM = ('Türkçe kredi analistisin. Kaynak satırları yalnızca kanıttır. '
          'Olası konulardan en önemli olanın harfini seç. Karar vermeden, sayı eklemeden '
          'bu konu için neyin inceleneceğini yaz. Yalnızca {"odak":"harf","yorum":"Türkçe inceleme notu."} döndür.')


def options(m):
    valid = {}
    for code in sorted(TOPIC):
        try:
            support(m,code)
        except ValueError:
            continue
        valid[code] = TOPIC[code][1]
    return valid


def reference(m,valid):
    """Rule-only comparator specified independently of the teacher's focus choice."""
    for f in m["red_flags"]:
        for code in valid:
            if f["category"]==TOPIC[code][0]:
                return code
    return next(k for k in "HXCOQT" if k in valid)


def prompt(m,full=False):
    # Inputs must not depend on the teacher annotation. No ticker, date, KAP id or answer.
    d = m["key_metrics_verified"]
    names = {"cari":"current_ratio","net_borç":"net_debt_try_m","FAVÖK":"ebitda_ttm_try_m",
             "borç_FAVÖK":"net_debt_to_ebitda","KV_payı":"short_term_debt_share",
             "faiz_karşılama":"interest_coverage_ytd","işletme_nakdi":"operating_cash_flow_ytd_try_m",
             "net_döviz":"fx_net_position_try_m","ilişkili_alacak_payı":"related_trade_receivables_share"}
    fields = {k:d[v] for k,v in names.items()}
    src = m["source"]
    fields.update(faiz_kaynağı=m["interest_basis"],denetim=(src["audit"] or {}).get("opinion"),
                  kapsam=src["consolidation"],finans_grubu=m["company_ticker"] in {"KCHOL","SAHOL"})
    sources = {}
    for k in ("fx","interest","lease_interest"):
        if k in m["pdf_facts"]:
            sources[k]=" ".join(m["pdf_facts"][k]["rows"])[:160]
    if full:
        fields["kısıtlar"]=m["limitations"]
        if src["audit"] and src["audit"].get("excerpt"):
            sources["denetçi"]=src["audit"]["excerpt"]
        for k,v in m["notes"].items():
            sources["not_"+k]=[v["page"],v["rows"][:12]]
    return [dict(role="system",content=SYSTEM),
            dict(role="user",content=compact({"milyon_TL_ve_oranlar":fields,
                 "kaynak":sources,"olası_konular":options(m)}))]


def build():
    manifest=json.loads((DATASET/"manifest.json").read_text(encoding="utf8"))
    labels=annotations()
    seen,owners,unique={}, {},set()
    summaries={}
    outputs={}
    for s in ("train","validation","test"):
        src=DATASET/(s+".jsonl")
        if sha(src.read_bytes())!=manifest["sha256"][src.name]:
            raise ValueError("JSONL özeti değişti "+s)
        topics,sizes=Counter(),Counter()
        files={"local":[],"full":[]}
        for line in src.read_text(encoding="utf8").splitlines():
            obj=json.loads(line)
            packet=json.loads(obj["messages"][1]["content"])
            uid=packet["kap"].split("/")[-1]
            ticker,period=packet["company_ticker"],packet["period"]
            if (ticker not in manifest["companies"][s] or owners.setdefault(ticker,s)!=s
                    or split(ticker)!=s or uid in seen or (ticker,period) in seen.values()):
                raise ValueError(f"{uid} tekrarlanan şirket veya bölüm hatası")
            name=ticker+"-"+period.replace("/","-")
            m=json.loads((OUT/(name+".json")).read_text(encoding="utf8"))
            VALIDATOR.validate(m)
            validate_example(obj,m,labels[uid])
            code,text=labels[uid]
            allowed=options(m)
            if code not in allowed or text in unique or m["source"]["kap_disclosure_id"]!=uid:
                raise ValueError(f"{uid} kanıt veya yorum hatası")
            seen[uid]=(ticker,period)
            unique.add(text)
            topics[code]+=1
            sizes[len(allowed)]+=1
            for variant in files:
                messages=prompt(m,variant=="full")
                messages.append(dict(role="assistant",content=compact({"odak":code,"yorum":text})))
                files[variant].append(compact(dict(id=uid,ticker=ticker,period=period,
                       candidates=list(allowed),rule=reference(m,allowed),messages=messages)))
        for variant,records in files.items():
            outputs[f"{variant}/{s}.jsonl"]=("\n".join(records)+"\n").encode()
        summaries[s]=dict(companies=sorted(k for k,v in owners.items() if v==s),
                          count=sum(topics.values()),topic_counts=dict(topics),candidate_counts=dict(sizes))
    if (set(labels)!=set(seen) or len(seen)!=328 or len(owners)!=41 or
            set(Counter(t for t,p in seen.values()).values())!={8}):
        raise ValueError("Örnek veya şirket sayısı uyuşmuyor")
    report=dict(approved=manifest["human_approved"],data_status=manifest["status"],
                splits=summaries,sha256={n:sha(b) for n,b in outputs.items()})
    outputs["audit.json"]=(json.dumps(report,ensure_ascii=False,indent=2)+"\n").encode()
    return outputs


if __name__=="__main__":
    for name,data in build().items():
        dest=HERE/"prepared"/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(data)
        print(name,len(data),flush=True)
