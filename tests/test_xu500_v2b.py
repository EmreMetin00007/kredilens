"""Verify the actual V2b Colab package offline. Never import its GPU entry points."""
import ast
import base64
import gzip
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from finetune.v2b.prepare import HERE, SRC, TARGET, TRAIN_SHA
from kredilens.kap import sha
from kredilens.xu500 import dashboard
from kredilens.xu500.lock import load


class V2bTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc=json.loads(TARGET.read_bytes())
        cls.cells={c["id"]:"".join(c["source"]) for c in doc["cells"] if c["cell_type"]=="code"}
        packed="".join(ast.literal_eval(next(node.value for node in ast.parse(src).body
                          if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Subscript)))
                       for name,src in cls.cells.items() if name.startswith("part"))
        cls.payload=gzip.decompress(base64.b64decode(packed,validate=True))
        cls.files=json.loads(cls.payload)
        cls.audit=json.loads(cls.files["audit.json"])

    def test_frozen_package(self):
        self.assertIn(sha(self.payload),self.cells["bundle"])
        self.assertEqual(self.audit["sha256"]["train.jsonl"],TRAIN_SHA)
        self.assertEqual(self.audit["sources"],dict(history=1979,new=341,pilot=258,revision=6))
        self.assertEqual(self.audit["human_approved"],0)
        old=json.loads((HERE/"xu500_v2a/audit.json").read_bytes())
        for part in ("validation.jsonl","test.jsonl"):
            self.assertEqual(self.audit["sha256"][part],old["sha256"][part])
        for name,digest in self.audit["sha256"].items():
            self.assertEqual(sha(self.files[name].encode()),digest)
        self.assertEqual(old["revision"],self.audit["revision"])
        self.assertIn(self.audit["parent_archive_sha256"],self.cells["setup"])

    def test_no_company_or_group_overlap(self):
        members={m["ticker"]:m for m in load()["members"]}
        used,groups=set(),{}
        for part,total,companies in [("train",2584,346),("validation",31,31),("test",28,28)]:
            rows=[json.loads(x) for x in self.files[part+".jsonl"].encode().splitlines()]
            self.assertEqual(len(rows),total)
            self.assertEqual(len({r["ticker"] for r in rows}),companies)
            for r in rows:
                member=members[r["ticker"]]
                self.assertEqual(member["split"],part)
                self.assertEqual(groups.setdefault(member["group"],part),part)
                self.assertNotIn(r["id"],used)
                used.add(r["id"])
                self.assertNotIn("expected",json.loads(r["messages"][1]["content"]))
                if part=="test":
                    self.assertEqual([m["role"] for m in r["messages"]],["system","user"])
                    self.assertIn(r["expected"],r["candidates"])

    def test_adapter_and_test_order(self):
        for key,src in self.cells.items():
            compile(src,key,"exec")
        for name in ("train.py","evaluate.py"):
            self.assertEqual(self.files[name],(SRC/name).read_text(encoding="utf8"))
            compile(self.files[name],name,"exec")
        for name,cell in (("setup","setup"),("launch","train")):
            self.assertEqual(self.cells[cell],(SRC/(name+".py")).read_text(encoding="utf8"))
        train=self.files["train.py"]
        self.assertIn("str(PARENT), is_trainable=True",train)
        self.assertNotIn("read_rows('test')",train)
        runner=next(ast.literal_eval(n.value) for n in ast.parse(self.cells["train"]).body
                    if isinstance(n,ast.Assign) and n.targets[0].id=="runner")
        compile(runner,"runner","exec")
        self.assertLess(runner.index('archive("adapter",files)'),runner.index('"-u","evaluate.py"'))

    def test_progress_is_separate(self):
        with TemporaryDirectory() as path, patch.object(dashboard,"ROOT",Path(path)):
            folder=Path(path)/"finetune"/"xu500_v2b"
            folder.mkdir(parents=True)
            status=dict(state="running",steps=3,total=323,observed="2026-12-18T12:00:00+03:00",
                        gpu="L4",checkpoint=True,checkpoint_step=1)
            (folder/"status.json").write_text(json.dumps(status))
            self.assertEqual(dashboard.training_status(),"")
            page=dashboard.training_status("V2b")
            self.assertIn("3 / 323",page)
            self.assertIn("1. adımda",page)
            self.assertNotIn("test tamamlandı",page)
