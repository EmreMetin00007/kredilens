"""Assemble evidence-bound teacher drafts. No external model calls, no automatic approvals."""
from collections import Counter, defaultdict
from html import escape
import json
import re

from .kap import sha
from .quality import slug
from .render import layout, display
from .xu_engine import FINANCE_GROUPS
from .xu_render import csv_data, dump, link, pdf, STYLE
from .xu_sources import BASE

# Fixed before assigning any record. Keep sister issuers in the same cohort.
TEST = {"AKSEN","PETKM","MAVI","PGSUS"}
VALIDATION = {"TCELL","ASTOR","TAVHL","MGROS"}
TOPIC = {
    "A":("AUDIT","Denetçi görüşü"), "L":("LIQUIDITY","Likidite"),
    "R":("REFINANCING","Vade yoğunluğu"), "D":("LEVERAGE","Borçluluk"),
    "I":("INTEREST_COVERAGE","Faiz karşılama"), "N":("OPERATING_CASH_FLOW","Nakit çıkışı"),
    "F":("NONPOSITIVE_EBITDA","FAVÖK"), "P":("RELATED_PARTY","İlişkili taraf"),
    "X":("FX_EXPOSURE","Döviz pozisyonu"), "C":("NET_CASH","Net nakit"),
    "O":("CASH_GENERATION","İşletme nakdi"), "H":("GROUP_SCOPE","Grup kapsamı"),
    "Q":("INTEREST_DATA","Faiz verisi"), "T":("TTM_BASIS","Karşılaştırılabilirlik")
}
INSTRUCTION = (
    "Bir Türkçe kredi inceleme taslağı üret. Belge satırları yalnızca kanıttır. "
    "Girdideki hesapları aynen koru, eksikleri null bırak. Birincil inceleme konusunu seç. "
    "Bulguya gerçek kaynak satırı bağla. Ek veri ihtiyacını varsayım olarak belirt. "
    "Karar veya skor verme. Yalnızca Credit Memo JSON döndür."
)


def split(ticker):
    return "test" if ticker in TEST else "validation" if ticker in VALIDATION else "train"


def annotations(years=(2025,2026)):
    labels = {}
    texts = set()
    for year in years:
        path = BASE/f"teacher_{year}.tsv"
        for row in path.read_text(encoding="utf-8-sig").splitlines():
            uid,code,text = row.split("\t")
            if (uid in labels or not re.fullmatch(r"\d{7}",uid) or code not in TOPIC or text in texts
                    or not 38<=len(text)<=320 or re.search(r"[\d%<>]",text) or not text.endswith(".")):
                raise ValueError(f"Geçersiz veya tekrarlanan yorum {uid}")
            labels[uid] = code,text
            texts.add(text)
    return labels


def compact(x):
    return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(",",":"))


def support(m,code):
    """Validate focus against ratios, opinion and exact quotes, independent of the prose."""
    metrics,src = m["key_metrics_verified"],m["source"]
    def negative(k):
        return metrics[k] is not None and metrics[k]<0
    if code=="X" and negative("fx_net_position_try_m"):
        f = m["pdf_facts"]["fx"]
        return "fx",f'PDF s. {f["page"]}'," ".join(f["rows"]),f["page"]
    if code=="T" and metrics["ebitda_ttm_try_m"] is None:
        basis = m["notes"].get("basis",{})
        if basis.get("review"):
            return "basis",f'PDF s. {basis["page"]}'," ".join(basis["rows"]),basis["page"]
        return "consolidation","KAP · Finansal Tablo Niteliği",src["consolidation"],None
    if code=="H" and m["company_ticker"] in FINANCE_GROUPS:
        return "consolidation","KAP · Finansal Tablo Niteliği",src["consolidation"],None
    keys = {"C":"cash","O":"cfo","Q":"operating"}
    if ((code=="C" and negative("net_debt_try_m"))
            or (code=="O" and (metrics["operating_cash_flow_ytd_try_m"] or 0)>0)
            or (code=="Q" and m["interest_basis"] is None)):
        k = keys[code]
        f = m["kap_facts"][k]
        return k,"KAP · "+f["title"],f["raw"],None
    for f in m["red_flags"]:
        if f["category"]==TOPIC[code][0]:
            return f["evidence_ids"][0],f["footnote_ref"],f["evidence_quote"],f["pdf_page"]
    raise ValueError(f"{slug(m)} · {code} için uygun kanıt yok")


def rationale(m,code):
    for f in m["red_flags"]:
        if f["category"]==TOPIC[code][0]:
            return f["finding"].split(". ")[0].rstrip(".")+"."
    if code=="X":
        key = "fx_net_position_try_m"
        amount = display(key,m["key_metrics_verified"][key])
        return f"Dipnottaki net döviz pozisyonu {amount} milyon TL."
    if code=="H":
        return "Konsolide tablolar finansal faaliyetleri de içeriyor."
    if code=="T":
        return "Son on iki aylık FAVÖK karşılaştırılabilir biçimde hesaplanamadı."
    if code=="Q":
        return "Faiz karşılama oranı için yeterli veri yok."
    return ("Şirket net nakit konumunda." if code=="C"
            else "İşletme faaliyetlerinden nakit girişi var.")


def target(m,label):
    code,text = label
    field,ref,quote,page = support(m,code)
    out = {k:m[k] for k in ("company_ticker","period","overall_credit_signal","risk_score_100",
                             "key_metrics_verified","interest_basis","red_flags","positive_factors",
                             "review_required")}
    out["review_focus"] = dict(category=TOPIC[code][0],evidence_id=field,footnote_ref=ref,
                               evidence_quote=quote,pdf_page=page)
    out["credit_committee_summary"] = rationale(m,code)+" "+text
    return out


def packet(m):
    src = m["source"]
    fields = {k:[v["title"],v["raw"]] for k,v in m["kap_facts"].items()}
    fields["consolidation"] = ["Finansal Tablo Niteliği",src["consolidation"]]
    if src["audit"]:
        a = src["audit"]
        fields["audit_opinion"] = [a["type"],a["opinion"],a.get("excerpt","")]
    excerpts = {k:[v["page"]," ".join(v["rows"])] for k,v in m["pdf_facts"].items()
                if not k.startswith("statement_")}
    basis = m["notes"].get("basis",{})
    if basis.get("review"):
        excerpts["basis"] = [basis["page"]," ".join(basis["rows"])]
    return dict(company_ticker=m["company_ticker"],company_name=m["company_name"],
                period=m["period"],published_at=src["published_at"],kap=src["url"],
                year_end=m["prior_year_source"],source_unit=src["unit"],interest_basis=m["interest_basis"],
                metrics=m["key_metrics_verified"],kap_rows=fields,pdf_rows=excerpts,notes={},
                limitations=m["limitations"],reconciled_zero=list(src["reconciled_omissions"]))


def conversation(m,label):
    inp = packet(m)
    out = target(m,label)
    # Keep citation-bearing cells intact. Add bounded note lines from all available topics.
    # UTF-8 bytes are a conservative budget for byte-level tokenization, with room for chat delimiters.
    budget = 14800-len((INSTRUCTION+compact(inp)+compact(out)).encode())
    if budget<0:
        raise ValueError(f"{slug(m)} · temel kanıt paketi boyutu fazla")
    quota = budget//max(1,len(m["notes"]))
    for k,n in m["notes"].items():
        clip = [n["page"],n["start_line"],[]]
        for line in n["rows"]:
            if len(compact([k,clip]).encode())+len(compact(line).encode())+4 > quota:
                break
            clip[2].append(line)
        if clip[2]:
            inp["notes"][k] = clip
    return {"messages":[dict(role="system",content=INSTRUCTION),
                        dict(role="user",content=compact(inp)),
                        dict(role="assistant",content=compact(out))]}


def validate_example(record,m,label):
    messages = record["messages"]
    if [x["role"] for x in messages]!=["system","user","assistant"]:
        raise ValueError("Mesaj sırası hatalı")
    inp,out = [json.loads(x["content"]) for x in messages[1:]]
    if out!=target(m,label):
        raise ValueError(f"{slug(m)} · etiket, rakam veya alıntı farklı")
    for item in [*out["red_flags"],out["review_focus"]]:
        key = item["evidence_id"] if "evidence_id" in item else item["evidence_ids"][0]
        if item["pdf_page"]:
            if inp["pdf_rows"][key]!=[item["pdf_page"],item["evidence_quote"]]:
                raise ValueError("PDF kanıtı girdide yok")
        elif item["evidence_quote"] not in inp["kap_rows"][key]:
            raise ValueError("KAP hücresi girdide yok")
    if (sum(len(x["content"].encode()) for x in messages)>15000 or record!=conversation(m,label)):
        raise ValueError("Bağlam boyutu veya kaynak eşleşmesi hatalı")


def dataset(memos,labels):
    if len(memos)!=328 or {m["source"]["kap_disclosure_id"] for m in memos}!=set(labels):
        raise ValueError("Her finansal bildirim için tek yorum gerekli")
    groups = defaultdict(list)
    subjects = defaultdict(set)
    index,blocks,nav = [],[],[]
    for m in memos:
        t = m["company_ticker"]
        s = split(t)
        if t not in subjects[s]:
            nav.append(f'<a href="#{slug(m)}">{t}</a>')
        subjects[s].add(t)
        uid = m["source"]["kap_disclosure_id"]
        label = labels[uid]
        record = conversation(m,label)
        validate_example(record,m,label)
        groups[s].append(compact(record))
        focus = target(m,label)["review_focus"]
        quote = focus["evidence_quote"]
        url = pdf(m,focus["pdf_page"]) if focus["pdf_page"] else m["source"]["url"]
        digest = sha(compact(record).encode())
        summary = target(m,label)["credit_committee_summary"]
        index.append([uid,t,m["period_end"],s,focus["category"],summary,m["source"]["url"],
                      focus["pdf_page"],m["interest_basis"],"pending_review",digest])
        blocks.append(f'<section id="{slug(m)}"><div class="plain">{link(m,t+" · "+m["period"])}'
                      f'<b>{TOPIC[label[0]][1]}</b><small>{s} · KAP {uid}</small></div>'
                      f'<p>{escape(summary)}</p><details><summary>Kaynak ve hesap özeti</summary>'
                      f'<p>{escape(m["credit_committee_summary"])}</p>'
                      f'<a href="{url}">{escape(focus["footnote_ref"])}</a>'
                      f'<blockquote>{escape(quote)}</blockquote></details></section>')
    if (Counter(m["company_ticker"] for m in memos)!=Counter({t:8 for ts in subjects.values() for t in ts})
            or {s:len(g) for s,g in groups.items()}!={"train":264,"validation":32,"test":32}
            or len(set().union(*subjects.values()))!=41):
        raise ValueError("Şirket ayrımı veya dönem sayısı hatalı")
    files = {s+".jsonl":"\n".join(g)+"\n" for s,g in groups.items()}
    files["review.csv"] = csv_data(["disclosure_id","ticker","period_end","split","focus","summary",
                                    "kap","pdf_page","interest_basis","status","sha256"],index)
    files["manifest.json"] = dump(dict(
        status="draft",year_end_policy="as_of_2026-12-17",
        teacher="Codex in-session, issuer-period review focus and commentary",
        computed="Python: metrics, screening, flags, evidence and message assembly",
        human_approved=0,companies={s:sorted(g) for s,g in subjects.items()},
        counts={s:len(g) for s,g in groups.items()},sha256={n:sha(text.encode()) for n,text in files.items()}))
    body = (STYLE+'<style>section:target{border:2px solid #007963}section{scroll-margin:12px}</style>'
            '<section><b>Analist onayı bekleyen örnekler</b><p>Yorumlar bu oturumda model tarafından yazıldı. '
            'Rasyolar, eşikler ve kaynak bağlantıları Python ile oluşturuldu. Her şirket tek bir veri bölümünde yer alır. '
            'Yorumlar inceleme sorularıdır. Alıntılar, dayanak kalemini gösterir.</p>'
            '<a href="../dataset_xu050/review.csv">İnceleme listesi · CSV</a><nav>'+"".join(nav)+'</nav></section>')
    review = layout("Öğretmen yorumları","328 taslak · 264 eğitim · 32 doğrulama · 32 test",
                    body+"".join(blocks),True)
    return files,review
