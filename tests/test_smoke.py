import json
import unittest

from scribe import factdiff, lint, local_ranker, spaceship_ratchet, stage_article, substack_api


class TestScribeSmoke(unittest.TestCase):
    def test_factdiff_exact(self):
        a = "We ran 136,899,648 multiply-adds and got 3FF6A09E667F3BCD on 16 bits."
        b = "On 16 bits we ran 136899648 multiply-adds and read 3FF6A09E667F3BCD."
        self.assertTrue(factdiff.diff_texts(a, b)["ok"])
        c = "On 16 bits we ran 136899640 multiply-adds and read 3FF6A09E667F3BCD."
        self.assertFalse(factdiff.diff_texts(a, c)["ok"])

    def test_lint_flags_slop_and_brand_case(self):
        bad = "Here's the thing: Colony built a transformative engine — it is seamless."
        res = lint.lint_text(bad, lowercase_brands=["colony"])
        self.assertGreaterEqual(res["flagged"], 1)
        flags = " ".join(res["hits"][0]["flags"])
        self.assertIn("EM-DASH", flags)
        self.assertIn("INFLATED-ADJ", flags)
        self.assertIn("BRAND-CASE", flags)

        clean = "We counted 136,899,648 multiply-adds in exact integers at colony."
        self.assertEqual(lint.lint_text(clean, lowercase_brands=["colony"])["flagged"], 0)

    def test_split_blocks_plate_regex_and_quotes(self):
        md = (
            "Title line\n\n"
            "Plate I. The carry table of 13-bit addition.\n\n"
            'Plate I counted the carries. Alex said "Very nice catch. We forgot overflow." Then he merged it.\n\n'
            "| col | val |\n|---|---|\n| a | 1 |\n"
        )
        blks = spaceship_ratchet.split_blocks(md, ["Title line"])
        self.assertEqual(blks[0]["kind"], "fixed")
        self.assertEqual(blks[1]["kind"], "fixed")
        self.assertEqual(blks[2]["kind"], "prose")
        self.assertEqual(len(blks[2]["sentences"]), 3)
        self.assertEqual(blks[3]["kind"], "fixed")
        self.assertTrue(blks[3]["is_table"])

    def test_valid_candidate_locks_numbers_quotes_and_commands(self):
        orig = 'Alex wrote "Very nice catch." and ran `speedrunpapi scan a.circom` on 4,099 tables.'
        good = 'On 4,099 tables, Alex ran `speedrunpapi scan a.circom` and wrote "Very nice catch."'
        bad_quote = 'On 4,099 tables, Alex ran `speedrunpapi scan a.circom` and wrote "Nice catch."'
        bad_num = 'On 4,098 tables, Alex ran `speedrunpapi scan a.circom` and wrote "Very nice catch."'
        bad_cmd = 'On 4,099 tables, Alex ran `speedrunpapi a.circom` and wrote "Very nice catch."'
        self.assertTrue(spaceship_ratchet.valid_candidate(good, orig))
        self.assertFalse(spaceship_ratchet.valid_candidate(bad_quote, orig))
        self.assertFalse(spaceship_ratchet.valid_candidate(bad_num, orig))
        self.assertFalse(spaceship_ratchet.valid_candidate(bad_cmd, orig))

    def test_prosemirror_builder(self):
        md = "My Title\n\nPlate I. First plate.\n\nFirst body paragraph.\n\n| k | v |\n|---|---|\n| x | 1 |\n"
        manifest = {"plates": [{"caption_prefix": "Plate I.", "file": "p1.png", "alt": "plate 1", "is_cover": True}], "equations": []}
        fake_up = lambda p: {"url": "https://cdn.example/p1.png", "imageWidth": 1600, "imageHeight": 900, "bytes": 1234, "contentType": "image/png"}
        doc, np_, ne_ = stage_article.build_prosemirror_doc(md, "My Title", manifest, fake_up, "https://pub.substack.com", 42)
        self.assertEqual(np_, 1)
        self.assertEqual(ne_, 0)
        self.assertEqual([n["type"] for n in doc["content"]], ["captionedImage", "paragraph", "code_block"])

    def test_text_to_prosemirror_strips_tables(self):
        raw = "Hello world.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nSecond line."
        body_json, words, paras = substack_api.text_to_prosemirror_json(raw)
        doc = json.loads(body_json)
        self.assertEqual(paras, 2)
        self.assertEqual(words, 4)
        self.assertEqual(len(doc["content"]), 2)

    def test_local_ranker_heuristic(self):
        res = local_ranker.heuristic_score("We checked 400 runs. All 400 passed cleanly.")
        self.assertTrue(res["hard_pass"])
        self.assertGreaterEqual(res["rank_score"], 80.0)

    def test_short_mode_whole_document_hillclimb(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            src_p = os.path.join(td, "src.md")
            fix_p = os.path.join(td, "fixed.txt")
            work_d = os.path.join(td, "work")
            locked_cite = "Citation 2026: https://example.org/proof"
            open(src_p, "w", encoding="utf-8").write(
                "Opening sentence with 20 circuits. Second sentence checks `rules.py` on all inputs.\n\n"
                + locked_cite
                + "\n"
            )
            open(fix_p, "w", encoding="utf-8").write(locked_cite + "\n")

            def fake_gen(sentences, prev_ctx, model, rescue_note=""):
                return {
                    0: {"a": "Plain opening covering 20 circuits.", "b": "Dropped number bad."},
                    1: {"a": "Next we checked `rules.py` across every input."},
                }

            def fake_scan(doc_text):
                score = 0.20
                if "Plain opening covering 20 circuits." in doc_text:
                    score += 0.40
                if "Next we checked `rules.py` across every input." in doc_text:
                    score += 0.35
                return {
                    "fraction_human": score,
                    "human_pct": round(score * 100),
                    "ai_pct": max(0, 100 - round(score * 100)),
                    "assisted_pct": 0,
                    "words": len(doc_text.split()),
                    "elapsed_s": 0.01,
                }

            summary = spaceship_ratchet.run_ratchet(
                source_path=src_p,
                work_dir=work_d,
                fixed_path=fix_p,
                bar=92,
                short_mode=True,
                use_meter=True,
                reset=True,
                generator_fn=fake_gen,
                scanner_fn=fake_scan,
            )
            kept = open(os.path.join(work_d, "kept.md"), encoding="utf-8").read()
            self.assertIn("mode: short", summary)
            self.assertIn("human 95", summary)
            self.assertIn("Plain opening covering 20 circuits.", kept)
            self.assertIn("Next we checked `rules.py` across every input.", kept)
            self.assertIn(locked_cite, kept)


if __name__ == "__main__":
    unittest.main()
