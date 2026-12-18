"""Extend the pilot schema without weakening the five-company checks."""
from copy import deepcopy
import re
import jsonschema

from .kap import tr_amount
from .quality import SCHEMA
from .xu_facts import SCALES
from .xu_engine import memo


def schema():
    obj = deepcopy(SCHEMA)
    obj["title"] = "KrediLens XU050 v1"
    obj.pop("$id",None)
    p = obj["properties"]
    string = dict(type="string",minLength=1)
    p.update(company_ticker=dict(type="string",pattern="^[A-Z0-9]{4,6}$"),
             period=dict(type="string",pattern=r"^20\d\d/(0[1-9]|1[0-2])$"),
             slot=dict(enum=[0,1,2,3]), period_end=string, company_name=string,
             method=dict(const="xu050-rules-v1"),
             interest_basis=dict(enum=[None,"pdf","pdf_partial","cashflow_adjustment"]))
    obj["required"] = list(p)
    src = p["source"]
    src["properties"].update(
        period_start=string, unit=dict(enum=list(SCALES)), unit_multiplier=dict(enum=list(SCALES.values())),
        consolidation=dict(enum=["Konsolide","Konsolide Olmayan"]),
        reconciled_omissions=dict(type="object",propertyNames=dict(enum=["due","short","long"]),
                                  additionalProperties=dict(type="object",minProperties=1,
                                                            additionalProperties=dict(type="integer"))),
        superseded_ids=dict(type="array",items=dict(type="string",pattern="^[0-9]{7}$")))
    src["required"] = list(src["properties"])
    for v in p["key_metrics_verified"]["properties"].values():
        v["type"] = ["number","null"]
    flag = p["red_flags"]["items"]
    flag["properties"].pop("metric")
    flag["properties"]["pdf_page"] = dict(type=["integer","null"],minimum=1)
    flag["properties"]["category"]["enum"].extend(["AUDIT","NONPOSITIVE_EBITDA"])
    flag["required"] = list(flag["properties"])
    p["kap_facts"]["required"] = ["assets","liabilities","equity","current_assets","current_liabilities"]
    p["pdf_facts"]["required"] = []
    p["notes"]["required"] = []
    p["notes"]["additionalProperties"]["properties"]["review"] = string
    return obj


XU_SCHEMA = schema()
jsonschema.Draft202012Validator.check_schema(XU_SCHEMA)
VALIDATOR = jsonschema.Draft202012Validator(XU_SCHEMA)


def verify(saved, pages, record, meta, facts, pdf, notes, prior):
    VALIDATOR.validate(saved)
    for item in [*saved["pdf_facts"].values(), *saved["notes"].values()]:
        i = item["start_line"]-1
        rows = item["rows"]
        if item["page"]>len(pages) or pages[item["page"]-1][i:i+len(rows)]!=rows:
            raise ValueError("Kaynak sayfadaki satırlar alıntıyla eşleşmedi")
        if "raw" in item:
            raw=item["raw"]
            comma="fiscal_start" in record and re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}",raw)
            value=int(raw.replace(",","")) if comma else tr_amount(raw)
            if raw not in " ".join(rows).split() or value!=item["value"]:
                raise ValueError("Tutar PDF satırında bulunamadı")
    for flag in saved["red_flags"]:
        key = flag["evidence_ids"][0]
        if key=="audit_opinion":
            quote = meta["audit"].get("excerpt",meta["audit"]["opinion"])
        elif key in facts:
            quote = facts[key]["raw"]
        else:
            quote = " ".join(pdf[key]["rows"])
        if flag["evidence_quote"]!=quote:
            raise ValueError("Bulgu kanıtı kaynaktan farklı")
    if memo(record, meta, facts, pdf, notes, prior)!=saved:
        raise ValueError("Rasyolar, bulgular veya dayanaklar yeniden üretilemedi")
