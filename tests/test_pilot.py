"""Offline acceptance checks. Run after building the pilot once."""
from copy import deepcopy
from datetime import date
import json
import unittest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import jsonschema
import pymupdf

from kredilens.engine import make_memo, ratio
from kredilens.kap import DATA, ROOT, pdf_body, pilot, tr_amount
from kredilens.notes import Report, extract_pages
from kredilens.quality import VALIDATOR, verify_memo

OUT = ROOT / "reports"


def read(name):
    return json.loads((OUT / (name+".json")).read_text(encoding="utf-8"))


class UnitTests(unittest.TestCase):
    def test_turkish_signed_amounts(self):
        self.assertEqual(tr_amount("(93.613.111)"), -93613111)
        self.assertEqual(tr_amount("-16.527.585"), -16527585)
        self.assertEqual(tr_amount("0"), 0)
        for bad in ("", "-", "1,23", "1.21", "1.00.100", "(6.000", "TL"):
            with self.assertRaises(ValueError):
                tr_amount(bad)

    def test_ratio_guards(self):
        self.assertIsNone(ratio(1, 0))
        self.assertIsNone(ratio(1, -1))
        self.assertEqual(ratio(-12, 6), -2)

    def test_pdf_transport(self):
        b = b"%PDF-1.7\n%%EOF\n"
        tag = bytes.fromhex("aced0005757200025b42acf317f8060854e00200007870")
        self.assertEqual(pdf_body(b), b)
        self.assertEqual(pdf_body(tag + len(b).to_bytes(4, "big") + b), b)
        for invalid in (tag+b"\0"*4+b, b"HTML", b"stray"+b, b[:-8]):
            with self.assertRaises(ValueError):
                pdf_body(invalid)

    def test_manifest(self):
        rows = list(pilot())
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({(t,d) for t,d,i in rows}), 20)
        self.assertEqual(len({t for t,d,i in rows}), 5)


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ford = read("FROTO-2025-12")
        cls.pages = extract_pages((DATA / "pdf/1555145.pdf").read_bytes())

    def verify(self, memo):
        f = self.ford
        verify_memo(memo, self.pages, f["source"], f["kap_facts"], f["pdf_facts"], f["notes"], None)

    def test_independent_ford_annual(self):
        self.verify(self.ford)
        a = self.ford["key_metrics_verified"]
        self.assertEqual(a["current_ratio"], 1.2371)
        self.assertEqual(a["net_working_capital_try_m"], 42833.128)
        self.assertEqual(a["net_debt_try_m"], 99193.516)
        self.assertEqual(a["short_term_debt_share"], 0.3882)
        self.assertEqual(a["ebitda_ttm_try_m"], 52105.072)
        self.assertEqual(a["net_debt_to_ebitda"], 1.9037)
        self.assertEqual(a["issuer_adjusted_net_debt_to_ebitda"], 1.4901)
        self.assertEqual(a["fx_net_position_try_m"], -93613.111)
        self.assertEqual(a["fx_after_additional_hedges_try_m"], 9122.716)
        self.assertEqual(self.ford["pdf_facts"]["fx"]["page"], 80)

    def test_eregl_lease_sign(self):
        m = read("EREGL-2025-12")
        self.assertEqual(m["pdf_facts"]["lease_interest"]["value"], -252129)
        self.assertEqual(m["key_metrics_verified"]["interest_expense_ytd_try_m"], 10056.358)
        self.assertEqual(m["pdf_facts"]["lease_interest"]["page"], 82)

    def test_currency_column_and_hedge(self):
        a = read("ARCLK-2026-09")["key_metrics_verified"]
        self.assertEqual(a["fx_net_position_try_m"], -88296.725)
        self.assertEqual(a["fx_after_additional_hedges_try_m"], -21657.377)
        self.assertEqual(read("TUPRS-2026-09")["key_metrics_verified"]["fx_after_additional_hedges_try_m"], -3423.343)
        self.assertIsNone(read("FROTO-2026-09")["key_metrics_verified"]["fx_after_additional_hedges_try_m"])

    def test_comparative_basis_and_ttm(self):
        m = read("FROTO-2026-09")
        self.assertEqual(m["notes"]["basis"]["coefficient"], "1.24317")
        self.assertEqual(m["key_metrics_verified"]["net_debt_to_ebitda"], 3.1069)
        self.assertEqual(m["key_metrics_verified"]["issuer_adjusted_net_debt_to_ebitda"], 1.8468)
        self.assertEqual(read("EREGL-2026-09")["notes"]["basis"]["coefficient"], "1")

    def test_wrong_period_or_issuer(self):
        for t,d in [("FROTO", date(2026,3,31)), ("TUPRS", date(2025,12,31))]:
            with self.assertRaises(ValueError):
                Report(self.pages, t, d)

    def test_prevent_lookahead(self):
        newer = deepcopy(self.ford)
        newer["source"]["published_at"] = "2027-01-01T00:00:00+03:00"
        m = read("FROTO-2026-03")
        with self.assertRaises(ValueError):
            make_memo("FROTO", date(2026,3,31), m["source"], m["kap_facts"], m["pdf_facts"], m["notes"], newer)

    def test_tampered_quote_and_metric(self):
        for field in ("quote", "number", "prose", "row"):
            m = deepcopy(self.ford)
            if field == "quote":
                m["red_flags"][0]["evidence_quote"] = "Uydurma alıntı"
            elif field == "number":
                m["key_metrics_verified"]["current_ratio"] = 88
            elif field == "row":
                m["notes"]["fx"]["rows"][1] = "Gerçek olmayan satır"
            else:
                m["credit_committee_summary"] += " Kâr 900 kat arttı."
            with self.assertRaises(ValueError):
                self.verify(m)

    def test_schema_blocks_unvalidated_score(self):
        m = deepcopy(self.ford)
        m["risk_score_100"] = 62
        with self.assertRaises(jsonschema.ValidationError):
            VALIDATOR.validate(m)

    def test_audit_scope(self):
        self.assertIn("emphasis", self.ford["notes"])
        self.assertIn("excerpt", read("SISE-2026-06")["source"]["audit"])
        self.assertEqual(read("ARCLK-2026-06")["source"]["audit"]["type"], "Sınırlı")
        self.assertIsNone(read("TUPRS-2026-03")["source"]["audit"])

    def test_pilot_outputs_and_links(self):
        paths = list(OUT.glob("*.html"))
        self.assertEqual(len(paths), 21)
        self.assertEqual(len(list(OUT.glob("*.json"))), 20)
        docs = set()
        for file in paths:
            soup = BeautifulSoup(file.read_text(encoding="utf-8"), "lxml")
            self.assertTrue(soup.find("h1"))
            if file.name != "index.html":
                m = read(file.stem)
                VALIDATOR.validate(m)
                self.assertEqual(len(soup.select("table tr")), len(m["key_metrics_verified"]))
                self.assertGreaterEqual(len(soup.select("details")), 7)
            for a in soup.select("a[href]"):
                href = urlsplit(a["href"])
                if href.scheme:
                    self.assertEqual((href.scheme, href.netloc), ("https","www.kap.org.tr"))
                elif href.path:
                    dst = (OUT / href.path).resolve()
                    self.assertTrue(dst.is_file() and dst.is_relative_to(ROOT))
                    if href.fragment.startswith("page="):
                        with pymupdf.open(dst) as doc:
                            self.assertIn(int(href.fragment[5:]), range(1, len(doc)+1))
                    if file.name == "index.html":
                        docs.add(dst.name)
                else:
                    self.assertIsNotNone(soup.find(id=href.fragment))
        self.assertEqual(len(docs), 20)
