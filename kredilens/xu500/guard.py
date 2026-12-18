"""Deterministic guard for draft annotations and student outputs. Never auto-approves."""
import json
import re
from ..notes import norm
from ..xu_teacher import support


def unique(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError("Yinelenen anahtar")
    return obj


def parse_answer(raw, allowed):
    obj=json.loads(raw,object_pairs_hook=unique)
    if type(obj) is not dict or set(obj)!={"odak","yorum"}:
        raise ValueError("Beklenen alanlar odak ve yorum")
    code,text=obj["odak"],obj["yorum"]
    if not isinstance(code,str) or code not in allowed:
        raise ValueError("Desteksiz konu")
    if (not isinstance(text,str) or not 38<=len(text)<=320 or text!=text.strip()
            or not text.endswith(".") or re.search(r"[\d%<>\n\r]",text)):
        raise ValueError("Yorum biçimi veya sayısal iddia")
    return code,text


def risks(text,d):
    folded=norm(text)
    reasons=[]
    favok=d["ebitda_ttm_try_m"]
    net=d["net_debt_try_m"]
    cfo=d["operating_cash_flow_ytd_try_m"]
    if re.search(r"\b(nakit|finansal|finansman|odeme) acigi(n|nin|na|ni)?\b",folded):
        reasons.append("Vade bazlı açık varsayımı")
    for s in re.split(r"[.!?]",folded):
        positive=re.search(r"\b(?:yuksek|pozitif) favok\b|\bfavok(?:'un|’un)? (?:pozitif|yuksek)\b",s)
        negative=re.search(r"\bnegatif favok\b|\bfavok (?:negatif|sifirin altinda)\b",s)
        if positive and re.search(r"\b(?:olusmadi\w*|yok|degil\w*|bulunma\w*)\b",s[positive.end():positive.end()+32]):
            negative,positive=True,False
        if (positive and (favok is None or favok<=0)) or (negative and (favok is None or favok>0)):
            reasons.append("FAVÖK yönü veya eksik veri")
        if re.search(r"\bnet nakit\b|\bnet nakd\w*",s) and (net is None or net>=0):
            reasons.append("Net nakit teyitsiz")
        if re.search(r"\b(?:faaliyet|isletme)(?:lerden|den|ten)? (?:nakit|nakdi) cikisi\b",s) and (cfo is None or cfo>=0):
            reasons.append("İşletme nakit çıkışı teyitsiz")
        if re.search(r"\b(?:faaliyet|isletme)(?:lerden|den|ten)? nakit girisi\b",s) and (cfo is None or cfo<=0):
            reasons.append("İşletme nakit girişi teyitsiz")
        if re.search(r"\b(kredi verilmeli|tahsis edilmeli|reddedilmeli|limit artirilmali|onaylanmali)\b",s):
            reasons.append("Tahsis kararı")
    return sorted(set(reasons))


def validate(m,raw,allowed):
    code,text=parse_answer(raw,allowed)
    support(m,code)
    problems=risks(text,m["key_metrics_verified"])
    if problems:
        raise ValueError(", ".join(problems))
    return code,text
