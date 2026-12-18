"""Independent checks for the completed December annotation queue."""
import json
import unittest
from collections import Counter

from kredilens.kap import sha
from kredilens.notes import norm
from kredilens.xu500.catalog import encode
from kredilens.xu500.dataset import DEST, labels
from kredilens.xu500.guard import parse_answer
from kredilens.xu500.lock import load


class HistoryBatchTests(unittest.TestCase):
    def test_reconstruct_queue_and_preserve_earlier_records(self):
        manifest=json.loads((DEST/"manifest.json").read_bytes())
        for name,digest in manifest["sha256"].items():
            self.assertEqual(sha((DEST/name).read_bytes()),digest)
        self.assertEqual(manifest["labelled_train"],2584)
        self.assertEqual(manifest["human_approved"],0)
        self.assertEqual((DEST/"teacher_queue.jsonl").read_bytes(),b"")
        self.assertEqual((DEST/"quarantine.jsonl").read_bytes(),b"")
        self.assertEqual(manifest["sha256"]["reserved.jsonl"],
                         "b3f59667887036f76c802bd09dccc8f6432e8b839e52307134ae7bd5d4695896")
        by_id=labels()
        owners={m["ticker"]:m["split"] for m in load()["members"]}
        prior, old_notes, queue = [], [], []
        tickers=set()
        comments=set()
        seen=set()
        topics=Counter()
        for raw,note in zip((DEST/"train_draft.jsonl").read_bytes().splitlines(),
                            (DEST/"labels.jsonl").read_bytes().splitlines(),strict=True):
            r, proof=json.loads(raw),json.loads(note)
            uid=r["id"]
            self.assertEqual(proof["id"],uid)
            self.assertNotIn(uid,seen)
            seen.add(uid)
            self.assertEqual(owners[r["ticker"]],"train")
            self.assertEqual(proof["status"],"draft")
            answer=r["messages"].pop()
            self.assertEqual(answer["role"],"assistant")
            code,comment=parse_answer(answer["content"],r["candidates"])
            self.assertEqual(by_id[uid],(code,comment,proof["source"]))
            self.assertEqual((code,comment),(proof["topic"],proof["comment"]))
            self.assertNotIn(norm(comment),comments)
            comments.add(norm(comment))
            if proof["source"]!="history":
                prior.append(raw+b"\n")
                old_notes.append(note+b"\n")
                continue
            queue.append(encode(r))
            topics[code]+=1
            tickers.add(r["ticker"])
            source=json.loads(r["messages"][1]["content"])["dayanaklar"][code]
            self.assertEqual(source,{"alan":proof["evidence_id"],"kaynak":proof["footnote_ref"],
                                     "alıntı":proof["evidence_quote"]})
            self.assertTrue(source["alıntı"].strip("0.- ,\n"))
            self.assertNotIn(comment,r["messages"][1]["content"])
        self.assertEqual((len(queue),len(tickers),len(prior),len(topics)),(1979,309,605,13))
        self.assertEqual(sha(b"".join(queue)),"88e7743c35eaccf7a5aea1162bf0930bcc0644e74c1b44389033b17e3e55fefd")
        self.assertEqual(sha(b"".join(prior)),"f9b8c831dc917166f0a6a2f12d99ad73d055b51642bc3f85146a174285d776e4")
        self.assertEqual(sha(b"".join(old_notes)),"27cd9aa20e937748d1da06d32856b1dcaa3bc9a449e05aa8dfa6d52676944538")
