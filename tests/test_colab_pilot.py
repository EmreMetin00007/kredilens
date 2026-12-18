"""Offline tests for the Colab experiment. No model, torch or network needed."""
import ast
import base64
import gzip
import json
import unittest

from finetune.prepare import HERE, build
from finetune.review import as_draft, lines, read_json, review_reasons, visible_focus
from kredilens.xu8 import OUT
from kredilens.xu_teacher import compact, split


class ColabPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {k:lines(HERE/f"prepared/full/{k}.jsonl") for k in ("train","validation","test")}

    def test_notebook_is_a_verified_snapshot(self):
        doc = read_json(HERE/"KrediLens_BIST50_Colab_v2.ipynb")
        self.assertEqual(doc["metadata"]["accelerator"],"GPU")
        self.assertIn("DRIVE_KAYDI = False","".join(doc["cells"][3]["source"]))
        for n, name in ((7,"colab_train.py"),(10,"colab_evaluate.py")):
            source = (HERE/name).read_text(encoding="utf8")
            compile(source,name,"exec")
            self.assertIn(source,"".join(doc["cells"][n]["source"]))
        package = None
        for cell in doc["cells"]:
            if cell["cell_type"]!="code":
                continue
            code = "".join(cell["source"])
            compile(code,cell["id"],"exec")
            self.assertFalse(cell["outputs"])
            self.assertNotIn("files.download(",code)
            for stmt in ast.parse(code).body:
                if isinstance(stmt,ast.Assign) and getattr(stmt.targets[0],"id",None)=="packed":
                    packed = ast.literal_eval(stmt.value)
                    package = json.loads(gzip.decompress(base64.b64decode(packed,validate=True)))
        generated = build()
        self.assertEqual(package["audit"],json.loads(generated["audit.json"]))
        for name in self.rows:
            self.assertEqual(package[name].encode(),generated[f"full/{name}.jsonl"])
            self.assertEqual(package[name].encode(),(HERE/f"prepared/full/{name}.jsonl").read_bytes())

    def test_issuer_split_and_target_isolation(self):
        used = set()
        prompts = set()
        for name, expected in (("train",264),("validation",32),("test",32)):
            self.assertEqual(len(self.rows[name]),expected)
            for row in self.rows[name]:
                self.assertEqual(name,split(row["ticker"]))
                self.assertNotIn(row["id"],used)
                used.add(row["id"])
                system, question, answer = row["messages"]
                prompt = question["content"]
                self.assertNotIn(prompt,prompts)
                prompts.add(prompt)
                gold = json.loads(answer["content"])
                self.assertNotIn(gold["yorum"],system["content"]+prompt)
                self.assertIn(gold["odak"],row["candidates"])
                self.assertIn(row["rule"],row["candidates"])
                self.assertEqual(row["candidates"],list(json.loads(prompt)["olası_konular"]))

    def test_memo_guards(self):
        for r in self.rows["test"]:
            memo = read_json(OUT/(r["ticker"]+"-"+r["period"].replace("/","-")+".json"))
            raw = r["messages"][-1]["content"]
            obj = json.loads(raw)
            result = as_draft(memo,raw)
            self.assertEqual(result["key_metrics_verified"],memo["key_metrics_verified"])
            self.assertTrue(result["review_required"])
            self.assertIsNone(result["risk_score_100"])
            for bad in [dict(obj,odak="?"),dict(obj,yorum=obj["yorum"]+" 15."),
                        dict(obj,risk_score_100=80),dict(obj,yorum=None)]:
                self.assertIsNone(as_draft(memo,compact(bad)))
            self.assertIsNone(as_draft(memo,'{"odak":"A",'+raw[1:]))
            self.assertIsNone(as_draft(memo,"[]"))

    def test_partial_answers_only_count_for_topic_diagnostic(self):
        partial = dict(pred=None,raw='{"odak":"F","yorum":"kesik',schema=False,format_ok=False)
        self.assertEqual(visible_focus(partial),"F")
        self.assertTrue(review_reasons(partial,{}))
        self.assertIsNone(visible_focus(dict(partial,raw='örnek {"odak":"F"}')))

    def test_unsupported_claims_are_held_for_review(self):
        memo = {"key_metrics_verified":{"ebitda_ttm_try_m":-8.0}}
        def check(text):
            pred = dict(raw=compact(dict(odak="F",yorum=text)),schema=True,format_ok=True)
            return review_reasons(pred,memo)
        self.assertTrue(check("Yüksek FAVÖK tutarı incelenmeli."))
        self.assertTrue(check("Finansal açığın kapanma süresi belirlenmeli."))
        self.assertTrue(check("Nakit açığı için kredi aranmalı."))
        self.assertFalse(check("FAVÖK tutarının işletme nakdi ile mutabakatı incelenmeli."))
