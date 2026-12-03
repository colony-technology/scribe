"""Unified recursive writing engine: single-axis candidate steering, integrity gates,
mathematical discourse-edit operator, local ranker, and closed-loop feedback refinement.
"""
import json
import os
import re
import subprocess
import time

from . import config, edit_operator, factdiff, lint, local_ranker
from .substack_api import SubstackClient

PLATE_CAPTION_RE = re.compile(r"^Plate\s+[IVX]+\.")
MIN_SCAN_WORDS = 115

DEFAULT_PRIMER = """Write directly as the author in first person. Stay inside the thought.

Writing rules:
- Use plain, ordinary verbs ("we ran", "we checked", "we counted", "it took", "it holds", "it stays") rather than clever essayist metaphors.
- Lead with the act, the measurement, or the direct consequence.
- Mix short declarative sentences (7-16 words) with natural spoken joins (", and", ", so", ", but", "because").
- Zero em-dashes, zero inflated adjectives, zero theatrical framing, zero restating closers, zero symmetrical closing pairs, zero fake typos.
- Preserve every number, unit, hex digest, URL, DOI, date, quotation inside "...", CLI command inside backticks, and proper name exactly."""


def quotes_of(text: str):
    return re.findall(r'"([^"]{4,})"', text)


def split_blocks(md_text: str, fixed_lines):
    fixed_set = {ln.strip() for ln in fixed_lines if ln.strip()}
    blocks = []
    for raw in re.split(r"\n\s*\n", md_text.strip()):
        b = raw.strip()
        if not b:
            continue
        lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
        is_table = (
            all(ln.startswith(("|", "![", "<")) for ln in lines)
            or b.startswith("```")
            or any(ch in b for ch in ("├─", "└─", "──►", "────"))
        )
        is_fixed = (
            (len(lines) == 1 and (lines[0] in fixed_set or bool(PLATE_CAPTION_RE.match(lines[0]))))
            or all(ln in fixed_set for ln in lines)
        )
        if is_table or is_fixed:
            blocks.append({"kind": "fixed", "text": b, "is_table": is_table})
        else:
            joined = " ".join(lines)
            sents, buf, in_q = [], [], False
            tokens = re.split(r"(\s+)", joined)
            for i, tok in enumerate(tokens):
                buf.append(tok)
                if '"' in tok and tok.count('"') % 2 == 1:
                    in_q = not in_q
                if not in_q and re.search(r'[.!?]["”]?$', tok):
                    nxt = tokens[i + 2] if i + 2 < len(tokens) else ""
                    if nxt and re.match(r'^[A-Za-z0-9"“(\[]', nxt):
                        s = "".join(buf).strip()
                        if s:
                            sents.append(s)
                        buf = []
            rem = "".join(buf).strip()
            if rem:
                sents.append(rem)
            blocks.append({"kind": "prose", "sentences": sents})
    return blocks


def valid_candidate(cand: str, orig: str, lowercase_brands=None) -> bool:
    if not cand:
        return False
    if factdiff.extract_numbers(cand) != factdiff.extract_numbers(orig):
        return False
    for q in quotes_of(orig):
        if q not in cand:
            return False
    for cmd in re.findall(r"`([^`]+)`", orig):
        if f"`{cmd}`" not in cand:
            return False
    if "\u2014" in cand:
        return False
    brands = lowercase_brands or [b.strip() for b in os.environ.get("SCRIBE_BRAND_LOWERCASE", "").split(",") if b.strip()]
    for b in brands:
        cap = b[0].upper() + b[1:]
        if re.search(rf"(?<![A-Za-z0-9/._-]){re.escape(cap)}\b", cand):
            return False
    return True


def _extract_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        raise RuntimeError(f"No JSON found in generator output: {text[:240]}")
    return json.loads(m.group(0))


def _load_clean_primer(custom_primer=None) -> str:
    if custom_primer:
        return custom_primer
    return DEFAULT_PRIMER


def call_cli_generator(sentences, prev_context: str, model: str, generator_cmd=None, primer=None, rescue_note: str = "", timeout: int = 120) -> dict:
    """Generate 4 clean linguistic rewrites per sentence with zero meta-pollution."""
    cli_bin = generator_cmd or os.environ.get("SCRIBE_GENERATOR_CMD", "agy")
    note_block = f"{rescue_note.strip()}\n\n" if rescue_note and rescue_note.strip() else ""
    prompt = (
        f"{_load_clean_primer(primer)}\n\n"
        f"Immediate context:\n\"\"\"\n{prev_context[-1200:]}\n\"\"\"\n\n"
        f"{note_block}"
        "For each numbered sentence below, write 4 distinct rewrites moving one axis at a time:\n"
        "  a = clause rhythm (split packed clauses or connect cleanly with ordinary commas, and, so, or but)\n"
        "  b = order (put the concrete action, observation, or physical result first)\n"
        "  c = tight cut (drop setup words and state only the concrete claim)\n"
        "  d = plain speech (how you say it aloud across a workbench with ordinary verbs)\n\n"
        "Output ONLY valid JSON:\n"
        "{\"items\": [{\"idx\": 0, \"a\": \"...\", \"b\": \"...\", \"c\": \"...\", \"d\": \"...\"}, ...]}\n\n"
        "Sentences:\n"
        + "\n".join(f"[{i}] {s}" for i, s in enumerate(sentences))
    )
    cmd = [cli_bin, "--model", model, "--dangerously-skip-permissions", "-p", prompt]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cli_bin}({model}) rc={r.returncode}: {(r.stderr or r.stdout)[:240]}")
    parsed = _extract_json(r.stdout)
    out = {}
    for it in parsed.get("items", []):
        idx = int(it["idx"])
        out[idx] = {k: str(it.get(k, "")).strip() for k in ("a", "b", "c", "d") if it.get(k)}
    return out


def render_document(state: dict, include_tables: bool = True, upto_block=None, extra_block_idx=None, extra_sentences=None) -> str:
    parts = []
    limit = len(state["blocks"]) if upto_block is None else min(len(state["blocks"]), upto_block + 1)
    for bi in range(limit):
        blk = state["blocks"][bi]
        if blk["kind"] == "fixed":
            if include_tables or not blk.get("is_table"):
                parts.append(blk["text"])
        else:
            sents = list(blk["kept"])
            if extra_block_idx == bi and extra_sentences:
                sents.extend(extra_sentences)
            if sents:
                parts.append(" ".join(sents))
    return "\n\n".join(parts) + "\n"


def render_full_with_override(state: dict, include_tables: bool = True, replace_pos=None, replace_text=None) -> str:
    parts = []
    for bi, blk in enumerate(state["blocks"]):
        if blk["kind"] == "fixed":
            if include_tables or not blk.get("is_table"):
                parts.append(blk["text"])
        else:
            sents = list(blk["kept"]) if blk.get("kept") else list(blk["source_sentences"])
            if replace_pos is not None and replace_pos[0] == bi:
                si = replace_pos[1]
                if 0 <= si < len(sents):
                    sents[si] = replace_text
            if sents:
                parts.append(" ".join(sents))
    return "\n\n".join(parts) + "\n"


def save_state(work_dir: str, state: dict):
    tmp = os.path.join(work_dir, "kept.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, os.path.join(work_dir, "kept.json"))
    if state.get("short_mode"):
        rendered = render_full_with_override(state, include_tables=True)
    else:
        upto = len(state["blocks"]) - 1 if state.get("completed") else min(state["cursor_block"], len(state["blocks"]) - 1)
        rendered = render_document(state, include_tables=True, upto_block=upto)
    with open(os.path.join(work_dir, "kept.md"), "w", encoding="utf-8") as fh:
        fh.write(rendered)


def _combined_local_score(doc_text: str, rb, op_profile) -> float:
    base = local_ranker.score_candidate(doc_text, model_bundle=rb)["rank_score"]
    op = edit_operator.score_text_residual(doc_text, profile=op_profile)
    # Penalize slop, self-sabotage, and operator residual cleanly without dominating ML ranker
    penalty = op["slop_load"] * 8.0 + op["self_sabotage"] * 12.0 + op["distance"] * 2.5
    return round(base - penalty, 3)


def run_ratchet(
    source_path: str,
    work_dir: str,
    fixed_path=None,
    model=None,
    rescue_model=None,
    ranker_model_path=None,
    bar: int = 94,
    floor: int = 85,
    top_k: int = 2,
    scan_interval: float = 9.5,
    block_mode: bool = False,
    short_mode: bool = False,
    use_meter: bool = True,
    max_rounds: int = 3,
    reset: bool = False,
    generator_fn=None,
    scanner_fn=None,
):
    os.makedirs(work_dir, exist_ok=True)
    state_path = os.path.join(work_dir, "kept.json")
    fixed_lines = open(fixed_path, encoding="utf-8").read().splitlines() if fixed_path else []
    fixed_set = {ln.strip() for ln in fixed_lines if ln.strip()}
    src_text = open(source_path, encoding="utf-8").read()

    primary_model = model or config.get_setting("SCRIBE_MODEL", "default_model", "gemini-4-hydrogen-low")
    sec_model = rescue_model or config.get_setting("SCRIBE_RESCUE_MODEL", "rescue_model", "gemini-3.8-flash-low")
    gen_fn = generator_fn or call_cli_generator

    if ranker_model_path is None:
        auto_rk = config.get_setting("SCRIBE_RANKER_MODEL", "ranker_model_path", None)
        if auto_rk and os.path.isfile(str(auto_rk)):
            ranker_model_path = str(auto_rk)
    op_profile = edit_operator.load_profile_safe(config.get_setting("SCRIBE_OPERATOR_PROFILE", "operator_profile_path", None))

    if os.path.exists(state_path) and not reset:
        state = json.load(open(state_path, encoding="utf-8"))
        print(f"resuming {work_dir}: block={state['cursor_block']} sent={state['cursor_sent']} tries={state['tries']}", flush=True)
    else:
        parsed = split_blocks(src_text, fixed_lines)
        blocks = [
            b if b["kind"] == "fixed" else {
                "kind": "prose",
                "source_sentences": b["sentences"],
                "kept": list(b["sentences"]) if short_mode else [],
            }
            for b in parsed
        ]
        state = {
            "source": os.path.abspath(source_path),
            "fixed": os.path.abspath(fixed_path) if fixed_path else None,
            "bar": bar,
            "floor": floor,
            "short_mode": short_mode,
            "model": primary_model,
            "rescue_model": sec_model,
            "cursor_block": 0,
            "cursor_sent": 0,
            "tries": 0,
            "completed": False,
            "blocks": blocks,
        }
        save_state(work_dir, state)

    rb = local_ranker.load_model(ranker_model_path) if ranker_model_path else None
    sub = None if (not use_meter or scanner_fn is not None) else SubstackClient(timeout=60, min_scan_interval=scan_interval)
    scan_fn = scanner_fn or (sub.scan_text if sub is not None else None)

    if short_mode:
        editable = []
        for bi, blk in enumerate(state["blocks"]):
            if blk["kind"] != "prose":
                continue
            for si, orig in enumerate(blk["source_sentences"]):
                if orig.strip() not in fixed_set:
                    editable.append((bi, si, orig))

        def eval_doc(doc_text):
            if scan_fn is not None:
                state["tries"] += 1
                res = scan_fn(doc_text)
                return float(res.get("fraction_human", res["human_pct"] / 100.0)), res
            sc = _combined_local_score(doc_text, rb, op_profile)
            pct = max(0, min(100, round(sc)))
            return pct / 100.0, {"human_pct": pct, "ai_pct": max(0, 100 - pct), "assisted_pct": 0, "words": len(doc_text.split()), "elapsed_s": 0.0}

        full_seed = render_full_with_override(state, include_tables=False)
        best_val, best_res = eval_doc(full_seed)
        print(f"short-mode baseline: score={best_res['human_pct']}% ({len(editable)} editable sentences)", flush=True)

        rounds = max(1, int(max_rounds))
        for rnd in range(1, rounds + 1):
            if not editable or best_val * 100.0 >= bar:
                break
            cur_doc = render_full_with_override(state, include_tables=False)
            cur_sents = [state["blocks"][bi]["kept"][si] for bi, si, _ in editable]
            cue = "" if rnd == 1 else edit_operator.plain_editorial_cue(cur_doc, profile=op_profile)
            var_map = gen_fn(cur_sents, cur_doc, model=primary_model, rescue_note=cue) if cue else gen_fn(cur_sents, cur_doc, model=primary_model)

            pool = {(bi, si): [state["blocks"][bi]["kept"][si]] for bi, si, _ in editable}
            for idx, (bi, si, orig) in enumerate(editable):
                for v in (var_map.get(idx) or {}).values():
                    if v and v not in pool[(bi, si)] and valid_candidate(v, orig):
                        pool[(bi, si)].append(v)

            if sec_model and best_val * 100.0 < bar:
                try:
                    sec_cue = edit_operator.plain_editorial_cue(cur_doc, profile=op_profile)
                    rmap = gen_fn(cur_sents, cur_doc, model=sec_model, rescue_note=sec_cue)
                    for idx, (bi, si, orig) in enumerate(editable):
                        for v in (rmap.get(idx) or {}).values():
                            if v and v not in pool[(bi, si)] and valid_candidate(v, orig):
                                pool[(bi, si)].append(v)
                except Exception as e:
                    print(f"  round {rnd} rescue err: {e}", flush=True)

            # Whole-document combined local-ranker + edit-operator jump
            saved_kept = {bi: list(blk["kept"]) for bi, blk in enumerate(state["blocks"]) if blk["kind"] == "prose"}
            for bi, si, orig in editable:
                scored = []
                for cand in pool[(bi, si)]:
                    dtxt = render_full_with_override(state, include_tables=False, replace_pos=(bi, si), replace_text=cand)
                    scored.append((_combined_local_score(dtxt, rb, op_profile), cand))
                scored.sort(key=lambda x: -x[0])
                state["blocks"][bi]["kept"][si] = scored[0][1]
            j_val, j_res = eval_doc(render_full_with_override(state, include_tables=False))
            print(f"  round {rnd} local jump: score={j_res['human_pct']}%", flush=True)
            round_improved = False
            if j_val > best_val + 0.001:
                best_val, best_res = j_val, j_res
                round_improved = True
                save_state(work_dir, state)
            else:
                for bi, klist in saved_kept.items():
                    state["blocks"][bi]["kept"] = klist

            # Recursive sentence-by-sentence hill-climb across the whole piece
            for bi, si, orig in editable:
                if best_val * 100.0 >= bar:
                    break
                cur = state["blocks"][bi]["kept"][si]
                alts = [c for c in pool[(bi, si)] if c != cur]
                scored = []
                for cand in alts:
                    dtxt = render_full_with_override(state, include_tables=False, replace_pos=(bi, si), replace_text=cand)
                    scored.append((_combined_local_score(dtxt, rb, op_profile), cand))
                scored.sort(key=lambda x: -x[0])
                for rsc, cand in scored[:top_k]:
                    dtxt = render_full_with_override(state, include_tables=False, replace_pos=(bi, si), replace_text=cand)
                    val, res = eval_doc(dtxt)
                    if val > best_val + 0.001:
                        state["blocks"][bi]["kept"][si] = cand
                        best_val, best_res = val, res
                        round_improved = True
                        state["cursor_block"] = bi
                        state["cursor_sent"] = si + 1
                        save_state(work_dir, state)
                        print(f"  [r{rnd} b{bi}:s{si}] KEEP score={res['human_pct']}% (local={rsc:.1f})", flush=True)
                        if best_val * 100.0 >= bar:
                            break
            if not round_improved and rnd >= 2:
                break

        state["completed"] = True
        save_state(work_dir, state)
        kept_md = os.path.join(work_dir, "kept.md")
        kept_txt = open(kept_md, encoding="utf-8").read()
        fd = factdiff.diff_texts(src_text, kept_txt)
        missing_fixed = [ln for ln in fixed_set if ln not in kept_txt]
        meter_line = (
            f"AI {best_res['ai_pct']}  assisted {best_res['assisted_pct']}  human {best_res['human_pct']} ({best_res['words']} words, {best_res['elapsed_s']}s)"
            if scan_fn is not None
            else "skipped (--no-meter)"
        )
        summary = (
            f"DONE | {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
            f"mode: short\n"
            f"model: {primary_model} (rescue: {sec_model})\n"
            f"kept_md: {kept_md}\n"
            f"tries: {state['tries']}\n"
            f"pangram: {meter_line}\n"
            f"factdiff: {factdiff.format_diff(fd)}\n"
            f"fixed_text: {'OK' if not missing_fixed else f'MISSING {len(missing_fixed)}'}\n"
        )
        open(os.path.join(work_dir, "DONE"), "w", encoding="utf-8").write(summary)
        print("\n" + summary, flush=True)
        return summary

    def rank_for_sentence(orig, dials, bi):
        cands = [("orig", orig)] + [(k, v) for k, v in dials.items() if v and v != orig]
        ranked, seen = [], set()
        for lbl, cand in cands:
            if cand in seen or not valid_candidate(cand, orig):
                continue
            seen.add(cand)
            sdoc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=[cand])
            tail_w = " ".join(sdoc.split()[-220:])
            sc = _combined_local_score(tail_w, rb, op_profile)
            ranked.append((sc, lbl, cand))
        if not ranked:
            ranked = [(0.0, "orig", orig)]
        ranked.sort(key=lambda x: -x[0])
        return ranked

    for bi in range(state["cursor_block"], len(state["blocks"])):
        blk = state["blocks"][bi]
        if blk["kind"] == "fixed":
            state["cursor_block"] = bi + 1
            state["cursor_sent"] = 0
            save_state(work_dir, state)
            continue

        start_si = state["cursor_sent"] if bi == state["cursor_block"] else 0
        rem = blk["source_sentences"][start_si:]
        if not rem:
            state["cursor_block"] = bi + 1
            state["cursor_sent"] = 0
            save_state(work_dir, state)
            continue

        prev_ctx = render_document(state, include_tables=False, upto_block=bi)
        print(f"\nblock {bi} ({len(rem)} sentences) -> {primary_model}", flush=True)
        var_map = gen_fn(rem, prev_ctx, model=primary_model)

        top_para, top_labels = [], []
        for rel_i, orig in enumerate(rem):
            if orig.strip() in fixed_set:
                top_para.append(orig)
                top_labels.append("fixed")
            else:
                rk = rank_for_sentence(orig, var_map.get(rel_i, {}), bi)
                top_para.append(rk[0][2])
                top_labels.append(rk[0][1])

        para_doc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=top_para)
        if not use_meter or len(para_doc.split()) < MIN_SCAN_WORDS:
            blk["kept"].extend(top_para)
            state["cursor_block"] = bi + 1
            state["cursor_sent"] = 0
            save_state(work_dir, state)
            print(f"  kept locally axes={top_labels}", flush=True)
            continue

        state["tries"] += 1
        para_res = scan_fn(para_doc)
        para_hum = para_res["human_pct"]
        print(f"  pass-1 score={para_hum}% ({para_res['elapsed_s']}s) axes={top_labels}", flush=True)
        if para_hum >= bar:
            blk["kept"].extend(top_para)
            state["cursor_block"] = bi + 1
            state["cursor_sent"] = 0
            save_state(work_dir, state)
            continue

        merged_map = {i: dict(var_map.get(i, {})) for i in range(len(rem))}
        best_hum, best_para = para_hum, top_para
        if sec_model:
            try:
                sec_cue = edit_operator.plain_editorial_cue(para_doc, profile=op_profile)
                rmap = gen_fn(rem, prev_ctx, model=sec_model, rescue_note=sec_cue)
                for i in range(len(rem)):
                    for k, v in rmap.get(i, {}).items():
                        merged_map[i][f"r_{k}"] = v
                r_para = [orig if orig.strip() in fixed_set else rank_for_sentence(orig, {f"r_{k}": v for k, v in rmap.get(i, {}).items()}, bi)[0][2] for i, orig in enumerate(rem)]
                r_doc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=r_para)
                state["tries"] += 1
                r_res = scan_fn(r_doc)
                print(f"  pass-2 score={r_res['human_pct']}% ({r_res['elapsed_s']}s)", flush=True)
                if r_res["human_pct"] > best_hum:
                    best_hum, best_para = r_res["human_pct"], r_para
                if best_hum >= bar:
                    blk["kept"].extend(best_para)
                    state["cursor_block"] = bi + 1
                    state["cursor_sent"] = 0
                    save_state(work_dir, state)
                    continue
            except Exception as e:
                print(f"  pass-2 err: {e}", flush=True)

        if block_mode or len(rem) <= 1:
            blk["kept"].extend(best_para)
            state["cursor_block"] = bi + 1
            state["cursor_sent"] = 0
            save_state(work_dir, state)
            continue

        for rel_i, orig in enumerate(rem):
            si = start_si + rel_i
            if orig.strip() in fixed_set:
                blk["kept"].append(orig)
                state["cursor_block"] = bi
                state["cursor_sent"] = si + 1
                save_state(work_dir, state)
                continue
            rk = rank_for_sentence(orig, merged_map.get(rel_i, {}), bi)
            best = None
            for rsc, lbl, cand in rk[:top_k]:
                sdoc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=[cand])
                state["tries"] += 1
                res = scan_fn(sdoc)
                hum = res["human_pct"]
                if best is None or hum > best[0] or (hum == best[0] and rsc > best[1]):
                    best = (hum, rsc, lbl, cand)
                if hum >= bar:
                    break
            blk["kept"].append(best[3])
            state["cursor_block"] = bi
            state["cursor_sent"] = si + 1
            save_state(work_dir, state)
            print(f"  [b{bi}:s{si}] {best[2]} score={best[0]}%", flush=True)

        state["cursor_block"] = bi + 1
        state["cursor_sent"] = 0
        save_state(work_dir, state)

    state["completed"] = True
    save_state(work_dir, state)

    kept_md = os.path.join(work_dir, "kept.md")
    kept_txt = open(kept_md, encoding="utf-8").read()
    fd = factdiff.diff_texts(src_text, kept_txt)
    missing_fixed = [ln for ln in fixed_set if ln not in kept_txt]
    meter_line = "skipped (--no-meter)"
    if use_meter and scan_fn is not None:
        full_doc = render_document(state, include_tables=False, upto_block=len(state["blocks"]) - 1)
        fres = scan_fn(full_doc)
        meter_line = f"AI {fres['ai_pct']}  assisted {fres['assisted_pct']}  human {fres['human_pct']} ({fres['words']} words, {fres['elapsed_s']}s)"

    summary = (
        f"DONE | {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
        f"model: {primary_model} (rescue: {sec_model})\n"
        f"kept_md: {kept_md}\n"
        f"tries: {state['tries']}\n"
        f"pangram: {meter_line}\n"
        f"factdiff: {factdiff.format_diff(fd)}\n"
        f"fixed_text: {'OK' if not missing_fixed else f'MISSING {len(missing_fixed)}'}\n"
    )
    open(os.path.join(work_dir, "DONE"), "w", encoding="utf-8").write(summary)
    print("\n" + summary, flush=True)
    return summary
