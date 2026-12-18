"""Offline eight-period XU050 reports and issuer-disjoint teacher drafts."""
import argparse

from .kap import ROOT
from .xu050 import emit, fetch, process
from .xu_history import eight_periods
from .xu_render import outputs
from .xu_teacher import annotations, dataset

OUT = ROOT/"reports_xu050_8q"
DATASET = ROOT/"dataset_xu050"


def publish(memos,rows,check):
    files,review = dataset(memos,annotations())
    reports = outputs(memos,rows)
    reports["review.html"] = review
    for folder,contents in [(DATASET,files),(OUT,reports)]:
        if check:
            extra = [f.name for f in folder.iterdir() if f.is_file() and f.name not in contents
                     and f.suffix in (".html",".json",".csv",".md",".jsonl")]
            if extra:
                raise ValueError(f"{folder} · beklenmeyen çıktı {extra}")
        for filename,text in contents.items():
            emit(folder/filename,text.encode("utf8"),check)
    print(f"{len(rows)} şirket-dönem · {len(memos)} rapor · {len(files)+len(reports)} çıktı")
    print(OUT/"index.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check",action="store_true",help="Ağ erişimi ve yazma olmadan doğrula")
    group.add_argument("--fetch",action="store_true",help="Yalnız eksik ham dosyaları KAP’tan al")
    args = parser.parse_args()
    rows = eight_periods()
    if args.fetch:
        fetch(rows)
    memos = process(rows,args.check,out=OUT,expected=328)
    publish(memos,rows,args.check)


if __name__=="__main__":
    main()
