"""Retry previously rejected periods and recheck dependent interim reports."""
from .catalog import HOME, save, encode
from .fetch import FAILED, ready, uid_of, acquire, queue
from .process import OUT, REVIEW, analyze, report_path
from .lock import load
import json


def repair(fetch=False, tickers=()):
    c=load()
    members={m["ticker"]:m["name"] for m in c["members"]}
    annual={}
    renewed=set()
    for r in queue(c):
        if tickers and r["ticker"] not in tickers:
            continue
        uid=uid_of(r)
        path=report_path(uid)
        key=(r["ticker"],r["year"] if r["quarter"]==4 else r["year"]-1)
        if path.exists() and key not in renewed:
            if not r["slot"]:
                m=json.loads(path.read_bytes())
                annual[(r["ticker"],m["period_end"])]=m
            continue
        if not path.exists() and not (REVIEW/path.name).exists() and not (FAILED/path.name).exists():
            continue
        try:
            if not ready(uid):
                if not fetch:
                    continue
                acquire(r)
            obj=analyze(r,members[r["ticker"]],annual)
        except (ValueError,KeyError,IndexError,ArithmeticError,RuntimeError) as e:
            print("İnceleme gerekli",uid,str(e)[:90],flush=True)
            continue
        if not r["slot"]:
            annual[(r["ticker"],obj["period_end"])]=obj
            renewed.add(key)
        if path.exists():
            old=json.loads(path.read_bytes())
            if old==obj:
                continue
            if old["prior_year_source"] or not obj["prior_year_source"] or old["source"]!=obj["source"]:
                raise ValueError("Önceki sonuçla beklenmeyen fark "+uid)
            save(HOME/"prior_versions"/path.name,encode(old))
        save(path,encode(obj))
        print("Doğrulandı",uid,r["ticker"],flush=True)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--fetch",action="store_true")
    p.add_argument("--tickers",nargs="*")
    args=p.parse_args()
    repair(args.fetch,args.tickers)
