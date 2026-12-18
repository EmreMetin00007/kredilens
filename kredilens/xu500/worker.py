"""One finite download pass with verified inputs and separate annotation queues."""
from datetime import datetime
import json
import os

from ..kap import IST
from .catalog import HOME, encode, save
from .fetch import run, CACHE, FAILED, uid_of
from .lock import load
from .process import Processor, OUT, REVIEW, report_path
from .dataset import Bundle
from .dashboard import publish

STATE=HOME/"progress.json"


def ids(folder):
    return {p.stem for p in folder.glob("*.json") if p.stem.isnumeric()}


def status(catalog):
    planned={uid_of(r) for r in catalog["records"] if r["status"]=="selected"}
    pilot={uid_of(r) for r in catalog["records"] if r["status"]=="pilot"}
    fetched=ids(CACHE)&planned
    good=ids(OUT)
    return dict(planned=len(planned),downloaded=len(fetched),verified=len(good&planned),
                pilot=len(good&pilot),fetch_errors=len((ids(FAILED)&planned)-fetched),
                manual=len((ids(REVIEW)&planned)-good))


def main():
    import msvcrt
    catalog=load()
    task=Processor(catalog)
    with (HOME/"collector.lock").open("a+b") as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        started=datetime.now(IST).isoformat(timespec="seconds")
        bundle=Bundle(catalog)
        def update(state,render=True):
            details=dict(status(catalog),state=state,pid=os.getpid(),started=started,
                         updated=datetime.now(IST).isoformat(timespec="seconds"))
            save(STATE,encode(details))
            print(details,flush=True)
            if render:
                try:
                    publish(catalog,details)
                except PermissionError as exc:
                    print("Açık panel sonraki adımda yenilenecek",exc,flush=True)
        update("running")
        try:
            saved=ids(OUT)
            review=ids(REVIEW)
            todo={uid_of(r):r for r in catalog["records"] if r["status"] in ("pilot","selected")}
            for uid,r in todo.items():
                path=report_path(uid)
                if uid not in saved and r["status"]=="pilot":
                    task(r)
                    saved.add(uid)
                if uid not in saved:
                    continue
                obj=json.loads(path.read_bytes())
                key=(obj["company_ticker"],obj["period_end"])
                if key in task.dates and task.dates[key]!=uid:
                    raise ValueError("Yinelenen dönem")
                task.dates[key]=uid
                if obj["slot"]==0:
                    task.annual[key]=obj
                bundle.add(r,obj)
            bundle.publish()
            update("running")
            processed=0
            def consume(row):
                nonlocal processed
                uid=uid_of(row)
                if uid in saved or uid in review:
                    return
                task(row)
                path=report_path(uid)
                if path.exists():
                    bundle.add(row,json.loads(path.read_bytes()))
                processed+=1
                if processed%16==0:
                    bundle.publish()
                if processed%8==0:
                    update("running")
            run(on_success=consume)
            bundle.publish()
            update("paused" if (HOME/"PAUSE").exists() else "pass_complete")
        except BaseException:
            update("interrupted",render=False)
            raise


if __name__=="__main__":
    main()
