"""Unified CLI entrypoint for scribe."""
import argparse
import importlib.util
import json
import os
import shutil
import sys

from . import __version__, factdiff, lint, local_ranker, revise, semantic, spaceship_ratchet, stage_article
from .substack_api import SubstackClient


def cmd_doctor(_args):
    py_ok = sys.version_info >= (3, 10)
    gen_cmd = os.environ.get("SCRIBE_GENERATOR_CMD", "agy")
    gen_path = shutil.which(gen_cmd)
    has_sklearn = importlib.util.find_spec("sklearn") is not None
    env_keys = ("SCRIBE_SUBSTACK_PUB", "SCRIBE_SUBSTACK_EMAIL", "SCRIBE_SUBSTACK_PASSWORD", "SCRIBE_SCAN_DRAFT_ID")
    env_state = {k: bool(os.environ.get(k)) for k in env_keys}

    print(f"scribe {__version__}")
    print(f"writing method      {semantic.METHOD_VERSION}")
    print("──────────────────────────────────────────────────────────────")
    print(f"python              {sys.version.split()[0]} ({'ok' if py_ok else 'upgrade to 3.10+'})")
    print(f"generator cli       {gen_path or f'not found ({gen_cmd})'}")
    print(f"local ml ranker     {'available (sklearn)' if has_sklearn else 'heuristic mode (install scikit-learn for ML)'}")
    for k, ok in env_state.items():
        print(f"{k:28s}{'set' if ok else 'unset'}")
    return 0 if py_ok else 1


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "revise":
        sys.exit(revise.run_revise(raw_argv[1:]))

    ap = argparse.ArgumentParser(prog="scribe", description="author-voiced publishing pipeline")
    ap.add_argument("--version", action="version", version=f"scribe {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="check environment readiness")
    sub.add_parser("revise", help="keep and review editorial revisions with protected passages")

    p_lint = sub.add_parser("lint", help="flag slop, frames, hedges, em-dashes, brand case")
    p_lint.add_argument("files", nargs="+")

    p_ov = sub.add_parser("overlap", help="measure lifted word runs against reference corpus")
    p_ov.add_argument("file")
    p_ov.add_argument("--corpus", nargs="+", required=True)
    p_ov.add_argument("--ngram", type=int, default=7)

    p_fd = sub.add_parser("factdiff", help="verify every number in source survives in candidate")
    p_fd.add_argument("source")
    p_fd.add_argument("candidate")

    p_rk = sub.add_parser("rank", help="score draft voice proximity and hard gates")
    p_rk.add_argument("file")
    p_rk.add_argument("--source", default=None)
    p_rk.add_argument("--fixed", default=None)
    p_rk.add_argument("--model", default=None)

    p_tr = sub.add_parser("train", help="train local TF-IDF + stylometric ranker")
    p_tr.add_argument("--human-dir", required=True)
    p_tr.add_argument("--model-dir", required=True)
    p_tr.add_argument("--out", required=True)

    p_sc = sub.add_parser("scan", help="run direct Substack API Pangram scan")
    p_sc.add_argument("files", nargs="+")
    p_sc.add_argument("--draft-id", type=int, default=None)

    p_run = sub.add_parser("run", help="reconstruct meaning, complete supported relations, realize and review prose")
    p_run.add_argument("--source", required=True)
    p_run.add_argument("--fixed", default=None)
    p_run.add_argument("--work-dir", required=True)
    p_run.add_argument("--model", default=None)
    p_run.add_argument("--rescue-model", default=None)
    p_run.add_argument("--ranker-model", default=None)
    p_run.add_argument("--bar", type=int, default=92)
    p_run.add_argument("--floor", type=int, default=85)
    p_run.add_argument("--top-k", type=int, default=2)
    p_run.add_argument("--scan-interval", type=float, default=9.5)
    p_run.add_argument("--block-mode", action="store_true")
    p_run.add_argument("--short-mode", action="store_true", help="whole-document hill-climb for short replies (150-400 words)")
    p_run.add_argument("--no-meter", action="store_true")
    p_run.add_argument("--reset", action="store_true")
    p_run.add_argument("--evidence", help="JSON map of source IDs to relevant verified excerpts")
    p_run.add_argument("--reviewer-model", default=None)
    p_run.add_argument("--voice", help="author-approved paired voice examples (default: local profile)")
    p_run.add_argument("--legacy", action="store_true", help="resume historical Spaceship jobs only")
    p_run.add_argument("--no-rescue", action="store_true", help=argparse.SUPPRESS)

    p_st = sub.add_parser("stage", help="upload plates and stage unpublished Substack draft")
    p_st.add_argument("--md", required=True)
    p_st.add_argument("--draft-id", type=int, default=0)
    p_st.add_argument("--title", required=True)
    p_st.add_argument("--subtitle", default="")
    p_st.add_argument("--manifest", default=None)
    p_st.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)

    if args.cmd == "doctor":
        sys.exit(cmd_doctor(args))

    if args.cmd == "lint":
        rc = 0
        for f in args.files:
            res = lint.lint_text(open(f, encoding="utf-8").read())
            for h in res["hits"]:
                print(f"{os.path.basename(f)}:{h['line']}: {'; '.join(h['flags'])}\n    {h['sentence']}")
            print(f"{res['flagged']} of {res['total']} sentences flagged  {os.path.basename(f)}")
            if res["flagged"] > 0:
                rc = 1
        sys.exit(rc)

    if args.cmd == "overlap":
        res = lint.overlap_text(open(args.file, encoding="utf-8").read(), args.corpus, n=args.ngram)
        print(f"lifted {res['lifted_pct']}%  longest run {res['longest_run']} words   ({res['words']} words, runs of {res['ngram']}+)")
        sys.exit(0)

    if args.cmd == "factdiff":
        res = factdiff.diff_texts(open(args.source, encoding="utf-8").read(), open(args.candidate, encoding="utf-8").read())
        print(factdiff.format_diff(res))
        sys.exit(0 if res["ok"] else 1)

    if args.cmd == "rank":
        src = open(args.source, encoding="utf-8").read() if args.source else None
        fxd = open(args.fixed, encoding="utf-8").read().splitlines() if args.fixed else None
        mb = local_ranker.load_model(args.model) if args.model else None
        res = local_ranker.score_candidate(open(args.file, encoding="utf-8").read(), model_bundle=mb, source_text=src, fixed_lines=fxd)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["hard_pass"] else 1)

    if args.cmd == "train":
        res = local_ranker.train_from_dirs(args.human_dir, args.model_dir, args.out)
        print(json.dumps(res, indent=2))
        sys.exit(0)

    if args.cmd == "scan":
        cli = SubstackClient()
        for f in args.files:
            res = cli.scan_text(open(f, encoding="utf-8").read(), draft_id=args.draft_id)
            print(f"AI {res['ai_pct']}  assisted {res['assisted_pct']}  human {res['human_pct']}   ({res['words']} words, {res['paragraphs']} paragraphs, {res['elapsed_s']}s)  {os.path.basename(f)}")
        sys.exit(0)

    if args.cmd == "run":
        if not args.legacy:
            result = semantic.run_semantic(args.source, args.work_dir, fixed_path=args.fixed, evidence_path=args.evidence, model=args.model, reviewer_model=args.reviewer_model, voice_path=args.voice, reset=args.reset)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.exit(0 if result["status"] == "ready-for-author" else 2)
        if not os.path.isfile(os.path.join(args.work_dir, "kept.json")) or args.reset:
            ap.error("--legacy is reserved for existing historical jobs; use a new work directory for semantic editing")
        spaceship_ratchet.run_ratchet(
            source_path=args.source,
            work_dir=args.work_dir,
            fixed_path=args.fixed,
            model=args.model,
            rescue_model=args.rescue_model,
            ranker_model_path=args.ranker_model,
            bar=args.bar,
            floor=args.floor,
            top_k=args.top_k,
            scan_interval=args.scan_interval,
            block_mode=args.block_mode,
            short_mode=args.short_mode,
            use_meter=not args.no_meter,
            reset=args.reset,
        )
        sys.exit(0)

    if args.cmd == "stage":
        rcpt = stage_article.stage_draft(
            md_path=args.md,
            title=args.title,
            draft_id=args.draft_id,
            subtitle=args.subtitle,
            manifest_path=args.manifest,
            dry_run=args.dry_run,
        )
        print(json.dumps(rcpt, indent=2))
        sys.exit(0)


if __name__ == "__main__":
    main()
