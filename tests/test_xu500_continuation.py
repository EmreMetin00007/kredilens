"""V2a regression checks, offline and without model loading."""
import ast
import base64
import gzip
import json
import unittest

from finetune.xu500_prepare import HERE, TARGET, snapshot
from finetune.xu500_review import score
from kredilens.kap import sha
from kredilens.xu500.dataset import DEST
from kredilens.xu500.lock import load
from kredilens.xu500.process import report_path
from kredilens.xu500.guard import validate


class ContinuationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = snapshot()
        cls.rows = {part:[json.loads(x) for x in cls.files[part+".jsonl"].splitlines()]
                    for part in ("train", "validation", "test")}
        cls.data = json.loads(cls.files["audit.json"])

    def test_fixed_members_and_no_answers_in_test(self):
        cohort = {m["ticker"]:m for m in load()["members"]}
        pilot = {r["ticker"] for r in cohort.values() if r["pilot"]}
        actual = set()
        groups = set()
        for part,n in [("train",360),("validation",31),("test",28)]:
            rows = self.rows[part]
            owners = {r["ticker"] for r in rows}
            group = {cohort[t]["group"] for t in owners}
            self.assertEqual(n,len(rows))
            self.assertFalse(actual & owners or groups & group)
            self.assertTrue(all(cohort[t]["split"]==part for t in owners))
            actual.update(owners)
            groups.update(group)
            if part!="train":
                self.assertFalse(owners & pilot)
            for r in rows:
                question=json.loads(r["messages"][1]["content"])
                self.assertEqual(set(r["candidates"]),set(question["dayanaklar"]))
                self.assertNotIn("expected",question)
                if part=="test":
                    self.assertEqual(["system","user"],[m["role"] for m in r["messages"]])
                    self.assertIn(r["expected"],r["candidates"])
                else:
                    memo = json.loads(report_path(r["id"]).read_bytes())
                    validate(memo,r["messages"][-1]["content"],r["candidates"])
        self.assertEqual(self.data["sources"],{"new":341,"revision":6,"pilot":13})
        self.assertEqual(self.data["human_approved"],0)
        self.assertEqual(len({r["ticker"] for r in self.rows["train"]}),328)
        waiting = {json.loads(l)["id"] for l in (DEST/"teacher_queue.jsonl").read_bytes().splitlines()}
        self.assertFalse(waiting & {r["id"] for r in self.rows["train"]})

    def test_notebook_includes_audited_code_and_data(self):
        doc=json.loads(TARGET.read_bytes())
        content={c["id"]:"".join(c["source"]) for c in doc["cells"] if c["cell_type"]=="code"}
        for k,s in content.items():
            compile(s,k,"exec")
        for k,name in [("setup","xu500_setup.py"),("train","xu500_launch.py")]:
            self.assertEqual(content[k],(HERE/name).read_text(encoding="utf8"))
        def literal(name,code):
            return next(ast.literal_eval(n.value) for n in ast.parse(code).body
                        if isinstance(n,ast.Assign) and getattr(n.targets[0],"id","")==name)
        packed = literal("packed",content["bundle"])
        raw = gzip.decompress(base64.b64decode(packed,validate=True))
        self.assertIn(sha(raw),content["bundle"])
        unpacked=json.loads(raw)
        for k,v in self.files.items():
            self.assertEqual(unpacked.pop(k),v)
        for k in ("xu500_train.py","xu500_eval.py"):
            self.assertEqual(unpacked[k],(HERE/k).read_text(encoding="utf8"))
            compile(unpacked[k],k,"exec")
        self.assertIn("is_trainable=True",unpacked["xu500_train.py"])
        self.assertIn("str(PARENT)",unpacked["xu500_train.py"])
        self.assertNotIn("get_peft_model(",unpacked["xu500_train.py"])
        self.assertNotIn("read_rows('test')",unpacked["xu500_train.py"])
        compile(literal("runner",content["train"]),"runner","exec")
        compile(literal("setup",content["setup"]),"setup","exec")
        self.assertIn(self.data["parent_archive_sha256"],content["setup"])
        self.assertIn(self.data["revision"],content["setup"])

    def test_only_evidence_backed_drafts(self):
        for r in self.rows["test"]:
            memo = json.loads(report_path(r["id"]).read_bytes())
            reply = dict(odak=r["expected"],yorum="İnceleme için dayanak belgenin aslı istenmeli.")
            draft, reason = score(memo,r,json.dumps(reply))
            self.assertIsNone(reason)
            self.assertIsNone(draft["risk_score_100"])
            self.assertTrue(draft["review_required"])
            self.assertEqual(memo["key_metrics_verified"],draft["key_metrics_verified"])
            self.assertEqual(draft["review_focus"]["evidence_quote"],
                             json.loads(r["messages"][1]["content"])["dayanaklar"][r["expected"]]["alıntı"])
            for bad in (dict(reply,odak="!"),dict(reply,yorum="Kredi için yüzde 9 faiz kesin olarak uygulanmalı.")):
                self.assertIsNone(score(memo,r,json.dumps(bad))[0])


if __name__=="__main__":
    unittest.main()
