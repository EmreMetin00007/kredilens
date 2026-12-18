"""Offline XU500 checks. They are independent of download progress."""
from collections import defaultdict,Counter
from datetime import date
import json
import unittest

from kredilens.kap import sha
from kredilens.xu_notes import comma_checks
from kredilens.xu500.catalog import HOME,universe
from kredilens.xu500.lock import load,choose,assignments,index_rows
from kredilens.xu500.guard import parse_answer,risks
from kredilens.xu500.process import fiscal_range,report_path
from kredilens.xu500.dataset import labels,Bundle
from kredilens.xu500.fetch import uid_of
from kredilens.xu_teacher import annotations


class UniverseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=load()
        cls.members=cls.c["members"]
        cls.rows=cls.c["records"]

    def test_frozen_kap_universe(self):
        current=list(universe())
        self.assertEqual([x["ticker"] for x in current],[x["ticker"] for x in self.members])
        self.assertEqual(500,len(set(x["oid"] for x in self.members)))
        self.assertEqual(4000,len(self.rows))
        self.assertEqual(Counter(x["status"] for x in self.rows),
                         dict(selected=2794,pilot=328,excluded=688,ambiguous=3,missing=187))
        ids=[uid_of(r) for r in self.rows if r["status"] in ("pilot","selected")]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(len(self.c['lists']),26)
        for file,digest in self.c["lists"].items():
            self.assertEqual(sha((HOME/"lists"/file).read_bytes()),digest)

    def test_company_split_and_group_isolation(self):
        groups=defaultdict(set)
        parts=assignments(self.members)
        for m in self.members:
            p=m["split"]
            self.assertEqual(p,parts[m["ticker"]]["split"])
            if p in ("train","test","validation"):
                groups[m["group"]].add(p)
            if p in ("test","validation"):
                self.assertFalse(m["pilot"])
        self.assertTrue(all(len(v)==1 for v in groups.values()))
        self.assertEqual(Counter(m["split"] for m in self.members),
            dict(train=347,validation=31,test=28,legacy_eval=8,excluded=86))
        for r in self.rows:
            self.assertEqual(r["split"],parts[r["ticker"]]["split"])

    def test_classification_recomputed_from_sources(self):
        listing,_,hashes=index_rows()
        self.assertEqual(hashes,self.c["lists"])
        for row in self.rows:
            kind,docs=choose(listing[(row['ticker'],row['year'],row['quarter'])])
            self.assertEqual(row['disclosures'],docs)
            if row['status']!='excluded':
                self.assertEqual('selected' if row['status']=='pilot' else row['status'],kind)

    def test_corrections_and_ambiguities(self):
        old=dict(id="1234567",published_at="2025-03-08",changed="DUZELTILEN")
        new=dict(id="1234568",published_at="2025-03-29",changed="DUZENLENEN")
        self.assertEqual(choose([old,new]),("selected",[new,old]))
        self.assertEqual(choose([old])[0],"ambiguous")
        self.assertEqual(choose([dict(old,changed=None),dict(new,changed=None)])[0],"ambiguous")
        self.assertEqual(choose([]),("missing",[]))

    def test_fiscal_boundary(self):
        cols=["Cari Dönem 31.10.2026","Cari Dönem 01.02.2026 - 31.10.2026"]
        self.assertEqual(fiscal_range(cols,2026,3),(date(2026,2,1),date(2026,10,31)))
        with self.assertRaises(ValueError):
            fiscal_range(cols,2026,2)
        with self.assertRaises(ValueError):
            fiscal_range(cols[1:],2026,3)

    def test_draft_provenance_and_holdout(self):
        new={uid:v for uid,v in labels().items() if v[2]=="new"}
        self.assertGreaterEqual(len(new),32)
        self.assertFalse(set(new)&set(annotations()))
        bundle=Bundle(self.c)
        for r in self.rows:
            if r["status"] not in ("selected","pilot") or uid_of(r) not in new:
                continue
            self.assertEqual(r["split"],"train")
            m=json.loads(report_path(uid_of(r)).read_bytes())
            bundle.add(r,m)
        self.assertEqual(len(bundle.entries),len(new))
        self.assertFalse(bundle.rejected)
        for record in bundle.entries:
            example=json.loads(record)
            q=json.loads(example["messages"][1]["content"])
            target=json.loads(example["messages"][2]["content"])
            self.assertCountEqual(q["dayanaklar"],example["candidates"])
            self.assertIn(target["odak"],q["dayanaklar"])
            self.assertNotIn(target["yorum"],example["messages"][1]["content"])

    def test_reviewed_period(self):
        uid="1648935"
        self.assertFalse(report_path(uid).is_file())
        self.assertTrue((HOME/"review"/(uid+".json")).exists())


class GuardTests(unittest.TestCase):
    def test_text_guards_and_negation(self):
        d={"ebitda_ttm_try_m":-20,"net_debt_try_m":150,"operating_cash_flow_ytd_try_m":-15}
        self.assertTrue(risks("Yüksek FAVÖK tutarı incelenmeli.",d))
        self.assertFalse(risks("Pozitif FAVÖK oluşmadığı için teminatlar incelenmeli.",d))
        self.assertFalse(risks("Pozitif FAVÖK desteği yok.",d))
        self.assertTrue(risks("Finansal açığın nedeni incelenmeli.",d))
        self.assertTrue(risks("Net nakit teyit edilmeli.",d))
        self.assertTrue(risks("İşletme nakit girişi doğrulanmalı.",d))
        self.assertFalse(risks("Net nakit varken işletme nakit çıkışı incelenmeli.",
                               dict(d,net_debt_try_m=-25)))
        for raw in ['{"odak":"A","odak":"L","yorum":"abc."}', '[]',
                    '{"odak":"F","yorum":"Tutarın 500 milyon olduğunu ayrıca teyit ediniz."}']:
            with self.assertRaises(ValueError):
                parse_answer(raw,{"F"})

    def test_grouped_amounts_require_two_current_column_matches(self):
        facts=dict(assets={"value":23123456},current_assets={"value":1234567})
        pdf=[["TOPLAM VARLIKLAR 23,123,456 21,987,500","Dönen varlıklar 1,234,567 1,322,423"]]
        self.assertEqual(len(comma_checks(pdf,facts)),2)
        self.assertEqual(comma_checks([pdf[0][:1]],facts),{})
        pdf[0][0]="TOPLAM VARLIKLAR 23,123,457 23,123,456"
        self.assertFalse(comma_checks(pdf,facts))
