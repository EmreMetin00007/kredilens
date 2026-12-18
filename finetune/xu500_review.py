"""Recompute the paired, unseen-company comparison and validate source-linked V2a drafts."""
from collections import Counter
from html import escape
import json
import math

from kredilens.render import layout
from kredilens.xu_render import STYLE, tiles, table
from kredilens.xu500.catalog import encode, save
from kredilens.xu500.guard import validate
from kredilens.xu500.process import report_path
from .review import as_draft, topic, lines, read_json, unique_keys
from .xu500_prepare import HERE, snapshot

RUN = HERE/"xu500_v2a"

# Post-run language review for this frozen output only. These notes do not rescore predictions.
NOTES = {
    "BANVT":"FAVÖK seçildi. Yorum tahsilat ve ödeme vadeleri ile sınırlı kaldı.",
    "DGNMO":"Borçluluk seçildi. Kâr tutarı ile vadenin süresi doğrudan karşılaştırılamaz.",
    "BURCE":"SOKE ile aynı cümle kullanıldı. Hangi hareketin inceleneceği belirsiz.",
    "SOKE":"BURCE ile aynı cümle kullanıldı. İstenen hesap dökümü belirtilmedi.",
    "ULUSE":"Kanıt ilişkili taraflardan alacağı gösteriyor. Yorum tahsilat gerçekleşmiş izlenimi veriyor.",
    "USHOL":"FAVÖK seçildi ancak açıklama faaliyet nakdine ve banka ödemelerine odaklandı."
}


def score(memo, row, raw):
    try:
        k,_ = validate(memo,raw,row["candidates"])
        draft = as_draft(memo,raw)
        if draft is None:
            raise ValueError("Biçim uyuşmazlığı")
        proof = json.loads(row["messages"][1]["content"])["dayanaklar"][k]
        if draft["review_focus"]["evidence_quote"]!=proof["alıntı"]:
            raise RuntimeError("Alıntı uyuşmazlığı")
        return draft, None
    except ValueError as exc:
        return None,str(exc)


def build(run=RUN):
    data=snapshot()
    audit=read_json(run/"audit.json")
    status=read_json(run/"status.json")
    notes=NOTES if status.get("archive_sha256")=="e7c2814fa6dc0b2189d7a0222a8ed339f273884e3141d789b9497c416267cbb8" else {}
    metrics=read_json(run/"metrics.json")
    results=read_json(run/"test.json")
    assert audit==json.loads(data["audit.json"])
    assert status["state"]=="complete" and status["code"]==0
    assert metrics["parent_archive_sha256"]==status["parent"]==audit["parent_archive_sha256"]
    assert metrics["revision"]==audit["revision"]
    assert [step["step"] for step in metrics["steps"]]==list(range(1,46))
    assert all(math.isfinite(step["loss"]) and step["grad_norm"]>0 for step in metrics["steps"])
    assert all(0<metrics[name+"_val_nll"]<100 for name in ("v1","v2"))
    rows=[json.loads(line) for line in data["test.jsonl"].splitlines()]
    ids={r["id"] for r in rows}
    assert len(ids)==len(rows)==results["n"]==28
    outputs={}
    for name in ("v1","v2"):
        pairs=lines(run/(name+".jsonl"))
        outputs[name]={p["id"]:p for p in pairs}
        assert set(outputs[name])==ids and len(pairs)==len(rows)
    count=Counter()
    details=[]
    checked=[]
    drafts=[]
    for r in sorted(rows,key=lambda x:x["ticker"]):
        uid=r["id"]
        m=read_json(report_path(uid))
        assert m["company_ticker"]==r["ticker"] and m["period"]==r["period"]
        expected=r["expected"]
        count["rule"]+=r["rule"]==expected
        item=dict(id=uid,ticker=r["ticker"],period=r["period"],expected=expected,rule=r["rule"])
        reports=[]
        for name in outputs:
            p=outputs[name][uid]
            assert (p["gold"],p["ticker"],p["period"],p["candidates"],p["rule"])==(
                expected,r["ticker"],r["period"],r["candidates"],r["rule"])
            # Independently check the format, including duplicate JSON keys.
            try:
                x=json.loads(p["raw"],object_pairs_hook=unique_keys)
            except ValueError:
                x=None
            schema=(type(x) is dict and set(x)=={"odak","yorum"} and type(x["odak"]) is str
                    and len(x["odak"])==1 and type(x["yorum"]) is str and bool(x["yorum"].strip()))
            pred=x["odak"] if schema else None
            assert pred==p["pred"] and (pred==expected)==p["correct"] and p["schema"]==schema
            count[name]+=pred==expected
            count[name+"_schema"]+=schema
            draft,reason=score(m,r,p["raw"])
            passed=draft is not None
            count[name+"_checked"]+=passed
            count[name+"_both"]+=passed and pred==expected
            if passed and name=="v2":
                drafts.append(dict(id=uid,source=m["source"]["url"],status="draft",**draft))
            item[name]=dict(pred=pred,passed=passed,reason=reason)
            comment=escape(x["yorum"] if schema else p["raw"])
            if reason:
                comment+="<br><small>Ek kontrol · "+escape(reason)+"</small>"
            if name=="v2" and r["ticker"] in notes:
                item[name]["review_note"]=notes[r["ticker"]]
                comment+='<br><small style="color:#8a4108">İçerik notu · '+escape(notes[r["ticker"]])+'</small>'
            reports.append(f'<td><b>{topic(pred)}</b><br>{comment}</td>')
        gain=item["v2"]["pred"]==expected
        prior=item["v1"]["pred"]==expected
        count["gained"]+=gain and not prior
        count["lost"]+=prior and not gain
        checked.append(item)
        details.append(f'<tr><td><a href="../../reports_xu500/{uid}.json">{escape(r["ticker"])}</a>'
                       f'<br>{escape(r["period"])}</td><td>{topic(expected)}<br><small>Python · {topic(r["rule"])}</small></td>'
                       +''.join(reports)+'</tr>')
    assert count["rule"]==results["rule_correct"]
    for name in outputs:
        assert count[name]==results[name]["correct"] and count[name+"_schema"]==results[name]["schema"]
    questions=[json.loads(r["messages"][1]["content"])["milyon_TL_ve_oranlar"] for r in rows]
    fx=sum(q["net_döviz"] is not None for q in questions)
    approx=sum(q["faiz_kaynağı"]=="cashflow_adjustment" for q in questions)
    missing=sum(q["faiz_karşılama"] is None for q in questions)
    coverage=dict(n=len(rows),fx=fx,approx_interest=approx,missing_coverage=missing)
    save(run/"drafts.jsonl",b"".join(encode(r) for r in drafts))
    save(run/"review.json",encode(dict(counts=dict(count),coverage=coverage,reviewed=checked,expert_approved=0)))
    cards=tiles([(title,f'{count[name]} / 28') for title,name in [
        ("Python konu eşleşmesi","rule"),("V1 konu eşleşmesi","v1"),("V2a konu eşleşmesi","v2"),("V2a denetimden geçen","v2_checked")]])
    compare=[]
    for name,label in [("v1","V1"),("v2","V2a")]:
        compare.append(f'<tr><td>{label}</td><td>{metrics[name+"_val_nll"]:.4f}</td>'
                       f'<td>{count[name+"_schema"]}</td><td>{count[name+"_checked"]}</td>'
                       f'<td>{count[name+"_both"]}</td></tr>')
    body=(STYLE+'<style>.pairs td{white-space:normal;text-align:left;vertical-align:top;min-width:120px}'
          '.pairs td:nth-child(n+3){min-width:260px;max-width:450px;overflow-wrap:anywhere}</style>'
          '<nav><a href="../../reports_xu500/index.html">BIST 500 paneli</a> · '
          '<a href="review.json">Kontrol sonuçları</a> · <a href="drafts.jsonl">İnceleme taslakları</a></nav>'
          +cards+'<section><h2>Aynı sorularla karşılaştırma</h2>'
          f'<p>V2a, V1’in kaçırdığı {count["gained"]} konuda öğretmenle eşleşti. '
          f'V1’in eşleştiği {count["lost"]} konuda ise eşleşmedi.</p>'
          +table(["Sürüm","Doğrulama kaybı","JSON şeması","Ek denetimi geçti","Denetim ve konu eşleşmesi"],compare)+
          '<p>Doğrulama kaybı 31 ayrı şirkette yanıt başına ortalama token kaybıdır. Daha düşük değer, verilen taslaklara daha iyi uyumu gösterir. '
          'Diğer sayılar farklı 28 test şirketine aittir. Ek kontroller biçimi, konu dayanağını ve belirli çelişkileri tarar. '
          'Yorumların tüm anlamını denetlemez. Referanslar uzman onayı almamıştır.</p>'
          f'<p>Net döviz pozisyonu {fx} örnekte doğrulandı. Bu test kur riski becerisini ölçmüyor. '
          f'Faiz gideri {approx} örnekte yaklaşık hesaplandı. {missing} örnekte faiz karşılama oranı yok.</p></section>'
          '<section class="pairs"><h2>Şirket bazında ilk yanıtlar</h2><p>Her şirketten son kullanılabilir dönem seçildi. '
          'Şirket kodu kaynak ve rasyo kaydını açar. Her iki model için üretim sınırı 96 token olarak belirlendi.</p>'
          +table(["Şirket","Taslak konu","V1","V2a"],details)+'</section>')
    save(run/"index.html",layout("BIST 500 · V1 ve V2a","Kredi incelemesi · 360 eğitim örneği · 45 güncelleme",body).encode())
    print(dict(count))
    return count


if __name__=="__main__":
    build()
