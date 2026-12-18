"""Join the Colab pilot's predictions to verified local evidence, without a model."""
import json
import re
from collections import Counter
from html import escape

from kredilens.xu_teacher import annotations, compact, target, validate_example, conversation, TOPIC
from kredilens.xu_render import STYLE, tiles, table
from kredilens.render import layout
from kredilens.xu_quality import VALIDATOR
from kredilens.xu8 import OUT
from .prepare import HERE, options, reference, prompt


def unique_keys(items):
    record = dict(items)
    if len(record)!=len(items):
        raise ValueError("Yinelenen JSON anahtarı")
    return record


def as_draft(memo, raw):
    try:
        answer = json.loads(raw, object_pairs_hook=unique_keys)
    except ValueError:
        return None
    if type(answer) is not dict or set(answer)!={"odak","yorum"}:
        return None
    focus, text = answer["odak"], answer["yorum"]
    if (type(focus) is not str or focus not in options(memo) or type(text) is not str
            or not 38<=len(text)<=320 or re.search(r"[\d%<>]",text) or not text.endswith(".")):
        return None
    label = (focus, text)
    obj = target(memo,label)
    validate_example(conversation(memo,label),memo,label)
    if (obj["risk_score_100"] is not None or obj["review_required"] is not True
            or obj["key_metrics_verified"]!=memo["key_metrics_verified"]):
        raise ValueError("Kredi taslağı güvenlik kontrolü başarısız")
    return obj


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def validate(run):
    records = lines(HERE/"prepared/full/test.jsonl")
    labels = annotations()
    test = read_json(run/"test.json")
    stats = read_json(run/"metrics.json")
    if len(stats["steps"])!=33 or len(records)!=test["n"] or len(records)!=32:
        raise ValueError("Eksik eğitim veya değerlendirme")
    predictions = {}
    for name in ("base","tuned"):
        pairs = lines(run/(name+".jsonl"))
        if len(pairs)!=32 or {p["id"] for p in pairs}!={r["id"] for r in records}:
            raise ValueError("Test bildirimleri eşleşmedi")
        predictions[name] = {p["id"]:p for p in pairs}
    reviews = []
    counts = Counter()
    for record in records:
        uid, ticker, period = record["id"],record["ticker"],record["period"]
        slug = ticker+"-"+period.replace("/","-")
        memo = read_json(OUT/(slug+".json"))
        VALIDATOR.validate(memo)
        topics = options(memo)
        gold, teacher = labels[uid]
        if (uid!=memo["source"]["kap_disclosure_id"] or record["messages"][:-1]!=prompt(memo,True)
                or record["rule"]!=reference(memo,topics) or gold not in topics):
            raise ValueError("Yerel veri değişmiş")
        counts["rule"] += gold==record["rule"]
        for name in predictions:
            p = predictions[name][uid]
            if (p["ticker"],p["period"],p["gold"],p["rule"],p["candidates"])!=(
                    ticker,period,gold,record["rule"],list(topics)):
                raise ValueError("Etiketler veya şirket eşleşmedi")
            raw = p["raw"]
            draft = as_draft(memo,raw)
            if (draft is not None)!=p["format_ok"]:
                raise ValueError("Taslak doğrulaması farklı")
            try:
                pair = json.loads(raw,object_pairs_hook=unique_keys)
            except ValueError:
                pair = None
            ok = (type(pair) is dict and set(pair)=={"odak","yorum"} and
                  isinstance(pair["odak"],str) and len(pair["odak"])==1 and
                  isinstance(pair["yorum"],str) and bool(pair["yorum"].strip()))
            focus = pair["odak"] if ok else None
            if focus!=p["pred"] or p["correct"]!=(focus==gold):
                raise ValueError("Tahmin uyuşmuyor")
            counts[name] += focus==gold
            counts[name+"_valid"] += draft is not None
        reviews.append((record,slug,teacher,predictions["base"][uid],predictions["tuned"][uid],draft))
    if counts["rule"]!=test["rule_correct"] or any(
            counts[k]!=test[k]["correct"] or counts[k+"_valid"]!=test[k]["format_ok"]
            for k in predictions):
        raise ValueError("Karşılaştırma sayıları tutarsız")
    return reviews, test, stats


def topic(code):
    return escape(TOPIC.get(code,("","Geçersiz"))[1])


def visible_focus(prediction):
    # Diagnostic only. A partial answer can never become a draft.
    match = re.match(r'^\s*\{\s*"odak"\s*:\s*"([A-Z])"\s*[,}]',prediction["raw"])
    return prediction["pred"] or (match.group(1) if match else None)


def review_reasons(prediction, memo):
    """Additional triage after inspecting this run. Does not change the test scores."""
    reasons = []
    if not prediction["format_ok"]:
        reasons.append("Yanıt, biçim ve kanıt denetiminin tüm koşullarını karşılamıyor.")
    if not prediction["schema"]:
        return reasons
    text = json.loads(prediction["raw"])["yorum"].lower()
    ebitda = memo["key_metrics_verified"]["ebitda_ttm_try_m"]
    if ebitda is not None and ebitda<=0 and re.search(r"\b(yüksek|pozitif)\s+favök\b",text):
        reasons.append("Yorumdaki FAVÖK nitelemesi sıfır veya negatif tutarla çelişiyor.")
    if re.search(r"\b(nakit|finansal|finansman) açığı(n|nın|na|nı)?\b",text):
        reasons.append("Yorumda açık varsayılıyor. Tutar ve vade bazında nakit planıyla doğrulanmalı.")
    return reasons


def build(run):
    reviews, test, stats = validate(run)
    drafts, flagged = [], []
    b, t = test["base"], test["tuned"]
    r = test["rule_correct"]
    base_focus = sum(visible_focus(p)==p["gold"] for _,_,_,p,_,_ in reviews)
    tuned_focus = sum(visible_focus(p)==p["gold"] for _,_,_,_,p,_ in reviews)
    assert tuned_focus==t["correct"]
    rows, sections = [], []
    for record,slug,teacher,base,tuned,draft in sorted(reviews,key=lambda x:(x[4]["correct"],x[1])):
        uid = record["id"]
        reasons = review_reasons(tuned,read_json(OUT/(slug+".json")))
        if reasons:
            flagged.append(dict(id=uid,ticker=tuned["ticker"],period=tuned["period"],reasons=reasons))
        elif draft is not None:
            drafts.append(draft)
        title = escape(record["ticker"]+" · "+record["period"])
        gold = tuned["gold"]
        color = "normal" if tuned["correct"] else "high"
        result = "Eşleşti" if tuned["correct"] else "Farklı"
        rows.append(f'<tr><td><a href="#i{uid}">{title}</a></td><td>{topic(gold)}</td>'
                    f'<td>{topic(record["rule"])}</td><td>{topic(visible_focus(base))}</td>'
                    f'<td>{topic(tuned["pred"])}</td><td><span class="{color}">{result}</span></td></tr>')
        detail = (f'<section id="i{uid}"><div class="plain"><b>{title}</b>'
                  f'<a href="../reports_xu050_8q/{slug}.html">Hesaplar ve dipnotlar</a>'
                  f'<a href="https://www.kap.org.tr/tr/Bildirim/{uid}">KAP {uid}</a>'
                  '<a href="#liste">Listeye dön</a></div>'
                  f'<p><b>Öğretmen · {topic(gold)}</b><br>{escape(teacher)}</p>')
        if reasons:
            detail += (f'<p class="accent"><b>QLoRA · {topic(tuned["pred"])} · İncelemeye ayrıldı</b><br>'
                       f'{escape(" ".join(reasons))}</p>')
        elif draft:
            focus = draft["review_focus"]
            detail += (f'<p><b>QLoRA · {topic(tuned["pred"])}</b><br>'
                       f'{escape(draft["credit_committee_summary"])}</p>'
                       f'<small>{escape(focus["footnote_ref"])}</small>'
                       f'<blockquote>{escape(focus["evidence_quote"])}</blockquote>')
        else:
            detail += '<p>Biçim veya kanıt kontrolü geçilemedi. Taslak üretilmedi.</p>'
        sections.append(detail+f'<details><summary>İki modelin ham yanıtları</summary><p>Temel Qwen<br>'
                        f'{escape(base["raw"])}</p><p>QLoRA<br>{escape(tuned["raw"])}</p></details></section>')
    cards = tiles([("Python kuralı",f'{r}/32'),("Temel Qwen",f'{base_focus}/32'),
                   ("QLoRA sonrası",f'{tuned_focus}/32'),("İnceleme taslağı",f'{len(drafts)}/32')])
    by_issuer = []
    for ticker in sorted(t["by_ticker"]):
        rr = sum(a["rule"]==p["gold"] for a,_,_,_,p,_ in reviews if a["ticker"]==ticker)
        bb = sum(visible_focus(p)==p["gold"] for _,_,_,p,_,_ in reviews if p["ticker"]==ticker)
        by_issuer.append(f'<tr><td>{escape(ticker)}</td><td>{rr}/8</td><td>{bb}/8</td>'
                         f'<td>{t["by_ticker"][ticker]}/8</td></tr>')
    body = (STYLE+'<style>section:target{border:2px solid #087767}section{scroll-margin:10px}'
            'details p{white-space:pre-wrap;overflow-wrap:anywhere}</style>'+cards+
            '<section><h2>Öğretmenle aynı inceleme konusunu seçen yanıtlar</h2>'
            '<p>Testte dört şirketin sekizer dönemi var. Eğitim ve doğrulama bu şirketleri içermiyor. '
            'Dönemler aynı şirkete ait olduğu için 32 bağımsız şirket gözlemi yok. '
            'Etiketler uzman onayı bekleyen model taslakları. Eşleşme kredi riski başarısını ölçmez.</p>'
            +table(["Şirket","Python kuralı","Temel Qwen","QLoRA"],by_issuer)+
            f'<p>İki modele de en fazla 96 yeni token verildi. Temel modelin {32-b["schema"]} yanıtında JSON '
            f'tamamlanmadı. Konu tablosu yarım kalan yanıtların başındaki odak harfini de sayar. '
            f'Tam JSON ve doğru odak birlikte arandığında temel model {b["correct"]}/32, '
            f'QLoRA {t["correct"]}/32 aldı.</p>'
            f'<p>32 doğrulama örneğinde ortalama yanıt kaybı temel modelde {stats["base_val_nll"]:.3f}, '
            f'eğitim sonrasında {stats["tuned_val_nll"]:.3f}. Düşük değer, referans yanıtların daha olası olduğunu gösterir.</p>'
            f'<p>QLoRA yanıtlarının {t["schema"]} tanesi istenen iki alanı içeriyor. '
            f'{t["eligible"]} yanıt kanıtla desteklenen bir konu seçti. '
            f'{t["has_number"]} yorum rakam veya yüzde işareti içeriyor. '
            f'{t["repeat_train"]} yorum eğitimdeki bir cümleyle aynı. '
            f'{t["distinct_outputs"]} farklı yanıt var.</p>'
            f'<p>{t["format_ok"]} yanıt biçim kontrolünden geçti. Test sonrasında eklenen iki kontrol, tutarla çelişen '
            'FAVÖK ifadelerini ve doğrulanmamış açık varsayımlarını incelemeye ayırıyor. '
            f'{len(drafts)} taslak kaldı. Bu ek kontroller yukarıdaki puanları değiştirmedi. '
            'Metinlerin doğruluğu ayrıca incelenmeli.</p>'
            '<p>Özetteki ilk cümle ve kanıt Python ile eklendi. İkinci cümle QLoRA çıktısıdır. '
            '<a href="pilot_01/drafts.jsonl">Kredi inceleme taslakları</a> · '
            '<a href="pilot_01/test.json">Test sonuçları</a></p></section>'
            '<h2 id="liste">Dönem karşılaştırması</h2><p>Önce farklı seçimler gösterilir. Ayrıntı için döneme tıklayın.</p>'
            +table(["Dönem","Öğretmen","Python","Temel Qwen","QLoRA","Öğretmenle uyum"],rows)+''.join(sections))
    (run/"drafts.jsonl").write_text("".join(compact(d)+"\n" for d in drafts),encoding="utf8")
    (run/"screening.json").write_text(json.dumps(dict(base_visible_match=base_focus,
            tuned_visible_match=tuned_focus,drafts=len(drafts),held_for_review=flagged),
            ensure_ascii=False,indent=2),encoding="utf8")
    html = layout("Qwen 2.5 · İlk eğitim sonuçları","BIST 50 · 41 şirket · 264 eğitim, 32 doğrulama ve 32 test örneği",body)
    (HERE/"pilot_01.html").write_text(html,encoding="utf8")
    print(len(reviews),"test kaydı,",len(drafts),"kaynağa bağlı taslak")


if __name__=="__main__":
    build(HERE/"pilot_01")
