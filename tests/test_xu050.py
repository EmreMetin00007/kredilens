"""Acceptance tests for the frozen XU050 sample. Run after the offline build."""
from collections import Counter
from copy import deepcopy
import csv
from decimal import Decimal as D
import json
import unittest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import jsonschema
import pymupdf

from kredilens.kap import ROOT
from kredilens.notes import extract_pages
from kredilens.quality import slug
from kredilens.xu050 import OUT, source
from kredilens.xu_engine import memo
from kredilens.xu_manifest import MANIFEST, load, validate
from kredilens.xu_quality import VALIDATOR, verify
from kredilens.xu_sources import EXCLUDED, BASE


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


class UniverseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load()

    def test_index_and_exclusions(self):
        self.assertEqual(len(self.rows),200)
        self.assertEqual(set(Counter(r["ticker"] for r in self.rows).values()),{4})
        self.assertEqual(Counter(r["exclusion"] for r in self.rows),
                         {None:164,"Banka":28,"Sigorta":4,"GYO":4})
        self.assertNotIn("ARCLK",{r["ticker"] for r in self.rows})

    def test_manifest_guards(self):
        for change in ("missing","date","duplicate","wrong_selection"):
            doc = read_json(MANIFEST)
            rows = doc["records"]
            if change=="missing":
                rows.pop()
            elif change=="date":
                rows[0]["disclosures"][0]["published_at"]="2026-12-18T12:00:00+03:00"
            elif change=="duplicate":
                rows[1]["disclosures"][0]["id"]=rows[0]["disclosures"][0]["id"]
            else:
                next(r for r in rows if r["ticker"]=="TTKOM" and len(r["disclosures"])>1)["disclosures"].reverse()
            with self.assertRaises(ValueError,msg=change):
                validate(doc)

    def test_source_lock_rejects_changed_digest(self):
        row = deepcopy(next(r for r in self.rows if not r["exclusion"]))
        row["financial_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"değişti"):
            source(row)


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = {}
        for row in load():
            if row["exclusion"]:
                continue
            t = row["ticker"]
            cls.reports[t,row["slot"]] = read_json(OUT/f'{t}-{row["end"][:7]}.json')

    def test_unique_outputs_and_schema(self):
        self.assertEqual(len(self.reports),164)
        self.assertEqual(len(list(OUT.glob("*-????-??.json"))),164)
        for (t,slot),m in self.reports.items():
            VALIDATOR.validate(m)
            self.assertNotIn(t,EXCLUDED)
            self.assertEqual((t,slot),(m["company_ticker"],m["slot"]))
            self.assertIsNone(m["risk_score_100"])
            self.assertTrue(m["review_required"])
            self.assertTrue((OUT/(slug(m)+".md")).is_file())
            self.assertEqual(bool(m["source"]["audit"]),bool((m["source"]["audit"] or {}).get("excerpt")))

    def test_fiscal_dates_and_corrections(self):
        self.assertEqual([self.reports["MAVI",s]["period_end"] for s in range(4)],
                         ["2026-01-31","2026-04-30","2026-07-31","2026-10-31"])
        self.assertEqual(self.reports["MAVI",1]["source"]["period_start"],"2026-02-01")
        self.assertEqual(sum(bool(self.reports["TTKOM",s]["source"]["superseded_ids"]) for s in range(4)),2)
        self.assertEqual(self.reports["TTKOM",1]["source"]["kap_disclosure_id"],"1603622")

    def test_scales_and_balances(self):
        self.assertEqual({m["source"]["unit_multiplier"] for m in self.reports.values()},{1,1000,1000000})
        for m in self.reports.values():
            f = {k:v["value"] for k,v in m["kap_facts"].items()}
            self.assertEqual(f["assets"],f["liabilities"]+f["equity"])
            expected = (sum(f.get(k,0) for k in ("short","due","long"))-f["cash"])*m["source"]["unit_multiplier"]
            self.assertLessEqual(abs(D(str(m["key_metrics_verified"]["net_debt_try_m"]))*1000000-expected),500)
            self.assertAlmostEqual(m["key_metrics_verified"]["current_ratio"],f["current_assets"]/f["current_liabilities"],delta=.000051)

    def test_switching_pdf_columns_and_scale(self):
        self.assertEqual(self.reports["TOASO",0]["key_metrics_verified"]["fx_net_position_try_m"],4393.831)
        self.assertEqual(self.reports["TOASO",3]["key_metrics_verified"]["fx_net_position_try_m"],3378.763)
        self.assertEqual(self.reports["PGSUS",0]["key_metrics_verified"]["fx_net_position_try_m"],-26980.959)
        self.assertEqual(self.reports["PGSUS",3]["key_metrics_verified"]["fx_net_position_try_m"],-32404.673)
        self.assertIsNone(self.reports["TAVHL",3]["key_metrics_verified"]["fx_net_position_try_m"])

    def test_ttm_and_scope_guards(self):
        for t,s in [("TOASO",1),("CANTE",3),("TRALT",3),("BTCIM",1)]:
            m = self.reports[t,s]
            self.assertIsNone(m["key_metrics_verified"]["net_debt_to_ebitda"])
            self.assertIsNone(m["key_metrics_verified"]["ebitda_ttm_try_m"])
        for t,s in [("CANTE",3),("TOASO",1)]:
            self.assertIn("review",self.reports[t,s]["notes"]["basis"])
        self.assertEqual(self.reports["OYAKC",3]["notes"]["basis"]["coefficient"],"1.24317")
        m = self.reports["PGSUS",1]
        def independent(x,previous=False):
            f = x["kap_facts"]
            def get(k):
                return (f[k]["prior_ytd"] if previous else f[k])["value"]
            return (get("operating")-get("other_income")-get("other_expense")+get("da"))*x["source"]["unit_multiplier"]
        expected = independent(self.reports["PGSUS",0])+independent(m)-independent(m,True)
        self.assertAlmostEqual(expected/1e6,m["key_metrics_verified"]["ebitda_ttm_try_m"],delta=.000501)

    def test_pilot_parity(self):
        for (t,s),m in self.reports.items():
            if t in ("FROTO","TUPRS","SISE","EREGL"):
                old = read_json(ROOT/"reports"/(slug(m)+".json"))
                self.assertEqual(m["key_metrics_verified"],old["key_metrics_verified"],slug(m))

    def test_tampering_rejected(self):
        r = next(r for r in load() if r["ticker"]=="TRALT" and r["slot"]==0)
        m = self.reports["TRALT",0]
        pages = extract_pages((BASE/"pdf"/(m["source"]["kap_disclosure_id"]+".pdf")).read_bytes())
        args = (pages,r,m["source"],m["kap_facts"],m["pdf_facts"],m["notes"],None)
        verify(m,*args)
        for k in ("quote","ratio","page","score"):
            x = deepcopy(m)
            if k=="quote":
                x["red_flags"][0]["evidence_quote"]="kaynakta olmayan ifade"
            elif k=="ratio":
                x["key_metrics_verified"]["current_ratio"]=99999
            elif k=="page":
                x["notes"]["fx"]["page"]=9999
            else:
                x["risk_score_100"]=90
            with self.assertRaises((ValueError,jsonschema.ValidationError),msg=k):
                verify(x,*args)

    def test_links_and_csv(self):
        index = BeautifulSoup((OUT/"index.html").read_text(encoding="utf8"),"lxml")
        self.assertEqual(len(index.select("tr[data-name]")),41)
        self.assertEqual(len(index.select("table")[1].select("tbody tr")),9)
        counts = {}
        for path in OUT.glob("*.html"):
            doc = BeautifulSoup(path.read_text(encoding="utf8"),"lxml")
            for a in doc.select("a[href]"):
                url = urlsplit(a["href"])
                if url.scheme:
                    self.assertEqual((url.scheme,url.hostname),("https","www.kap.org.tr"))
                    continue
                target = (OUT/url.path).resolve()
                self.assertTrue(target.is_file(),target)
                if url.fragment.startswith("page="):
                    if target not in counts:
                        with pymupdf.open(target) as pdf:
                            counts[target] = len(pdf)
                    self.assertTrue(1<=int(url.fragment[5:])<=counts[target])
        self.assertEqual(len(counts),165)
        for file,n in [("metrics.csv",164),("universe.csv",200)]:
            with (OUT/file).open(encoding="utf-8-sig",newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream,delimiter=";"))),n)
