"""Offline acceptance checks for the eight-period build."""
from collections import Counter
from copy import deepcopy
import csv
from datetime import date, timedelta
import json
import unittest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import pymupdf

from kredilens.kap import sha
from kredilens.quality import slug
from kredilens.xu050 import OUT as FIRST
from kredilens.xu8 import OUT,DATASET
from kredilens.xu_engine import ttm
from kredilens.xu_history import eight_periods
from kredilens.xu_quality import VALIDATOR
from kredilens.xu_sources import EXCLUDED
from kredilens.xu_teacher import annotations,split,validate_example,conversation


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class EightPeriodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = eight_periods()
        cls.labels = annotations()
        cls.by_id = {m["source"]["kap_disclosure_id"]:m for m in
                     (read(p) for p in OUT.glob("*-????-??.json"))}

    def test_coverage(self):
        self.assertEqual(len(self.rows),400)
        self.assertEqual(Counter(r["exclusion"] for r in self.rows),{None:328,"Banka":56,"Sigorta":8,"GYO":8})
        self.assertEqual(len(self.by_id),328)
        self.assertEqual(set(self.labels),set(self.by_id))
        self.assertEqual(len({(r["ticker"],r["end"]) for r in self.rows}),400)
        for r in self.rows:
            if r["ticker"] in EXCLUDED:
                self.assertTrue(all(d["id"] not in self.by_id for d in r["disclosures"]))
                continue
            m = self.by_id[r["disclosures"][0]["id"]]
            self.assertEqual((r["ticker"],r["end"]),(m["company_ticker"],m["period_end"]))
            VALIDATOR.validate(m)

    def test_prior_matches_immediately_preceding_fiscal_year_end(self):
        lookup = {m["source"]["url"]:m for m in self.by_id.values()}
        for m in self.by_id.values():
            if m["slot"]==0:
                self.assertIsNone(m["prior_year_source"])
                continue
            prior = lookup[m["prior_year_source"]]
            self.assertEqual(m["company_ticker"],prior["company_ticker"])
            self.assertEqual(date.fromisoformat(m["source"]["period_start"]),
                             date.fromisoformat(prior["period_end"])+timedelta(days=1))
            self.assertLess(prior["source"]["published_at"],m["source"]["published_at"])
        year_ago = self.by_id["1399066"]
        current = self.by_id["1605544"]
        with self.assertRaisesRegex(ValueError,"kapanış"):
            ttm(dict(slot=1,ticker="AKSEN"),current["source"],current["kap_facts"],current["notes"],year_ago)

    def test_original_unchanged(self):
        found = 0
        for m in self.by_id.values():
            old = FIRST/(slug(m)+".json")
            if old.exists():
                self.assertEqual(m,read(old))
                found+=1
        self.assertEqual(found,164)

    def test_special_periods_and_amendments(self):
        self.assertEqual(self.by_id["1408001"]["period_end"],"2025-01-31")
        self.assertEqual(self.by_id["1447001"]["source"]["period_start"],"2025-02-01")
        self.assertEqual(self.by_id["1541081"]["period"],"2025/09")
        self.assertTrue(self.by_id["1541081"]["source"]["published_at"].startswith("2026-01-12"))
        self.assertEqual(sum(bool(m["source"]["superseded_ids"]) for m in self.by_id.values()),6)
        for m in self.by_id.values():
            for uid in m["source"]["superseded_ids"]:
                self.assertNotIn(uid,self.by_id)

    def test_unsupported_values_are_null(self):
        self.assertIsNone(self.by_id["1435204"]["key_metrics_verified"]["ebitda_ttm_try_m"])
        self.assertIn("review",self.by_id["1435204"]["notes"]["basis"])
        self.assertIsNone(self.by_id["1398789"]["key_metrics_verified"]["interest_coverage_ytd"])
        self.assertEqual(self.by_id["1430488"]["key_metrics_verified"]["fx_net_position_try_m"],9189.875)
        self.assertEqual(self.by_id["1601474"]["key_metrics_verified"]["fx_net_position_try_m"],8144.336)

    def test_records_splits_and_provenance(self):
        manifest = read(DATASET/"manifest.json")
        self.assertEqual(manifest["human_approved"],0)
        for name,digest in manifest["sha256"].items():
            self.assertEqual(sha((DATASET/name).read_bytes()),digest)
        owners,seen={},set()
        for s,n in [("train",264),("validation",32),("test",32)]:
            lines = (DATASET/(s+".jsonl")).read_text(encoding="utf8").splitlines()
            self.assertEqual(len(lines),n)
            for line in lines:
                record=json.loads(line)
                inp,answer=[json.loads(x["content"]) for x in record["messages"][1:]]
                self.assertTrue({"red_flags","review_focus","overall_credit_signal",
                                 "credit_committee_summary"}.isdisjoint(inp))
                uid=inp["kap"].split("/")[-1]
                self.assertNotIn(uid,seen)
                seen.add(uid)
                m=self.by_id[uid]
                t=m["company_ticker"]
                self.assertEqual(owners.setdefault(t,s),s)
                self.assertEqual(split(t),s)
                self.assertEqual(answer["key_metrics_verified"],m["key_metrics_verified"])
                self.assertIsNone(answer["risk_score_100"])
                self.assertTrue(answer["review_required"])
                validate_example(record,m,self.labels[uid])
        self.assertEqual(seen,set(self.by_id))
        self.assertEqual(Counter(owners.values()),{"train":33,"validation":4,"test":4})
        self.assertEqual(owners["TRALT"],owners["TRMET"])
        self.assertEqual(owners["AEFES"],owners["CCOLA"])
        self.assertEqual(owners["KCHOL"],owners["FROTO"])

    def test_rejects_altered_quote_metric_and_input(self):
        uid="1566776"
        m,label=self.by_id[uid],self.labels[uid]
        record=conversation(m,label)
        for change in ("quote","metric","input","summary","focus"):
            copy=deepcopy(record)
            pos=1 if change=="input" else 2
            obj=json.loads(copy["messages"][pos]["content"])
            if change=="quote":
                obj["review_focus"]["evidence_quote"]="yanlış alıntı"
            elif change=="metric":
                obj["key_metrics_verified"]["current_ratio"]=907
            elif change=="summary":
                obj["credit_committee_summary"]+=" Hatalı rakam 202."
            elif change=="focus":
                obj["review_focus"]["category"]="AUDIT"
            else:
                obj["pdf_rows"]["fx"][1]="değişti"
            copy["messages"][pos]["content"]=json.dumps(obj)
            with self.assertRaises(ValueError):
                validate_example(copy,m,label)
        with self.assertRaises(ValueError):
            conversation(m,("A",label[1]))

    def test_all_local_targets_and_pages(self):
        counts={}
        review=BeautifulSoup((OUT/"review.html").read_text(encoding="utf8"),"lxml")
        anchors = {x["id"] for x in review.select("section[id]")}
        self.assertEqual(anchors,{slug(m) for m in self.by_id.values()})
        index=BeautifulSoup((OUT/"index.html").read_text(encoding="utf8"),"lxml")
        self.assertEqual(len(index.select("tr[data-name]")),41)
        self.assertTrue(all(len(row.select("td:last-child a"))==8 for row in index.select("tr[data-name]")))
        for path in OUT.glob("*.html"):
            doc = BeautifulSoup(path.read_text(encoding="utf8"),"lxml")
            for a in doc.select("a[href]"):
                url=urlsplit(a["href"])
                if url.scheme:
                    self.assertEqual((url.scheme,url.hostname),("https","www.kap.org.tr"))
                    continue
                target=(OUT/url.path).resolve() if url.path else path
                self.assertTrue(target.is_file(),target)
                if url.fragment.startswith("page="):
                    if target not in counts:
                        with pymupdf.open(target) as pdf:
                            counts[target]=len(pdf)
                    self.assertTrue(1<=int(url.fragment[5:])<=counts[target])
                elif url.fragment:
                    self.assertEqual(target.name,"review.html")
                    self.assertIn(url.fragment,anchors)
        self.assertEqual(len(counts),329)
        for path,n in ((OUT/"metrics.csv",328),(OUT/"universe.csv",400),(DATASET/"review.csv",328)):
            with path.open(encoding="utf-8-sig",newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream,delimiter=";"))),n)
