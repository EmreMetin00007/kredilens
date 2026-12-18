import argparse

from .kap import ROOT
from .quality import process
from .render import outputs


def main():
    parser = argparse.ArgumentParser(description="KAP kredi istihbaratı pilotu")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true", help="Eksik KAP dosyalarını al")
    mode.add_argument("--check", action="store_true", help="Dosyaları değiştirmeden kaynaklardan doğrula")
    args = parser.parse_args()
    out = ROOT / "reports"
    records = process(args.fetch, out if args.check else None)
    if not args.check:
        out.mkdir(exist_ok=True)
    for name, text in outputs(records):
        path = out / name
        if args.check:
            if path.read_text(encoding="utf-8") != text:
                raise ValueError(f"Çıktı farklı {name}")
        else:
            tmp = path.with_suffix(path.suffix+".tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            tmp.replace(path)
    print(f"{len(records)} rapor {'doğrulandı' if args.check else 'üretildi'} · {out / 'index.html'}")


if __name__ == "__main__":
    main()
