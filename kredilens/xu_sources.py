"""Frozen XU050 research sample from the public KAP index and company report listings."""
import json
import re
from threading import Lock
import time
from urllib.request import urlopen, Request
import gzip
from urllib.error import HTTPError

import pymupdf

from .kap import DATA, KAP, RAW, pdf_body
from .notes import lines, norm

BASE = DATA / "xu050"
ASOF = "2026-12-17"
INDEX_URL = "https://www.kap.org.tr/tr/Endeksler"
INDEX_PDF = "https://www.kap.org.tr/tr/api/company/indices/pdf/endeksler"
LISTING = "https://www.kap.org.tr/tr/bildirim-sorgu-sonuc?member={}&disclosureClass=FR"
EXCLUDED = {k: "Banka" for k in "AKBNK GARAN HALKB ISCTR TSKB VAKBN YKBNK".split()}
EXCLUDED.update(EKGYO="GYO", TURSG="Sigorta")
PERIODS = [(2025, 4), (2026, 1), (2026, 2), (2026, 3)]
GATE = Lock()
_next_request = 0.


def download(url, path, marker):
    global _next_request
    if path.exists():
        return path.read_bytes()
    path.parent.mkdir(exist_ok=True, parents=True)
    for attempt in range(5):
        try:
            while True:
                with GATE:
                    delay = _next_request - time.monotonic()
                    if delay <= 0:
                        _next_request = time.monotonic() + 2.2
                        break
                time.sleep(delay)
            with urlopen(Request(url, headers={"Accept-Encoding": "gzip"}), timeout=65) as response:
                data = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
            if marker not in data:
                raise ValueError(f"Beklenmeyen içerik {url} {data[:18]!r}")
            if marker == b"%PDF":
                pdf_body(data)
            tmp = path.with_suffix(path.suffix+".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            return data
        except (OSError, HTTPError) as exc:
            if isinstance(exc, HTTPError) and exc.code == 429:
                delay = exc.headers.get("Retry-After","")
                cooldown = max(90 * (attempt+1), int(delay) if delay.isdigit() else 0)
                print("429", path.name, "bekleme", cooldown, flush=True)
                with GATE:
                    _next_request = max(_next_request, time.monotonic()+cooldown)
                if attempt == 4:
                    raise
                continue
            if attempt == 4 or (isinstance(exc, HTTPError) and exc.code < 500):
                raise
            time.sleep(4 * (attempt+1))


def membership():
    path = BASE / "endeksler.pdf"
    raw = pdf_body(path.read_bytes())
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if doc.metadata["creationDate"][2:10] != ASOF.replace("-", ""):
            raise ValueError("Endeks tarihi farklı")
        body = "\n".join(l for pg in list(range(3, 6)) for l in lines(doc[pg]))
    block = body.split("BIST 50\n", 1)[1].split("\nBIST 30", 1)[0]
    expected = re.findall(r"^\d+ ([A-Z0-9]+) ", block, re.M)
    records = json.loads((BASE/"members.json").read_text(encoding="utf8"))
    if len(set(expected)) != 50 or expected != [x["stockCode"] for x in records]:
        raise ValueError("KAP Endeksler PDF ve şirket listesi uyuşmuyor")
    return records


def records(html, start):
    content = html.decode("utf8")
    parts = []
    for s in re.findall(r'self\.__next_f\.push\((\[1,".*?"\])\)</script>', content):
        parts.append(json.loads(s)[1])
    text = "".join(parts)
    return json.JSONDecoder().raw_decode(text[text.index(start):])[0]


def listed(company):
    t = company["stockCode"]
    url = LISTING.format(company["mkkMemberOid"])
    s = download(url, BASE/"list"/f"{t}.html", b"disclosureBasic")
    rows = records(s, '[{"disclosureBasic":')
    reports = [r["disclosureBasic"] for r in rows
               if r["disclosureBasic"]["title"] == "Finansal Rapor"]
    return reports


def rawfile(uid, ext):
    name = f"{uid}.{ext}"
    return RAW / name if (RAW/name).is_file() else BASE/"raw"/name


def html(uid):
    return download(KAP+str(uid), rawfile(uid, "html"), b"financial-header-title")


def attachments(content):
    return dict(re.findall(r'href="(https://www.kap.org.tr/tr/api/file/download/[0-9a-f]{32})">([^<]+)', content.decode()))


def turkish_file(content):
    links = attachments(content)
    if len(links) == 1:
        return next(iter(links))
    candidates = [url for url, name in links.items() if not re.search(
        r'english|ingiliz|(?<![a-z])(?:en|eng|ing|cmb)(?![a-z])|financial|consolidated|report|statement',
        norm(name))]
    if len(candidates) != 1:
        raise ValueError(f"Ek seçimi belirsiz {list(links.values())}")
    return candidates[0]


def get_pdf(uid, url):
    return pdf_body(download(url, rawfile(uid,"pdf"), b"%PDF"))
