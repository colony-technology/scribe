"""Spaceship 4-dial single-axis ratchet with crash-proof checkpoints and strict fact/quote locking.

Single-dial steering and attention-lock mechanics adapt Chuanqi Sun's Spaceship IDE:
https://github.com/chuanqisun/spaceship
"""
import json
import os
import re
import subprocess
import time

from . import factdiff, lint, local_ranker
from .substack_api import SubstackClient

PLATE_CAPTION_RE = re.compile(r"^Plate\s+[IVX]+\.")
MIN_SCAN_WORDS = 115

DEFAULT_PRIMER = """Write directly as the author in first person. Never narrate about the author from outside.

Voice discipline:
- Plain, ordinary verbs ("we ran", "we checked", "we counted", "it took") instead of clever essayist metaphors.
- Lead with the act, the observation, or the plain consequence.
- Mix short declarative sentences (7-14 words) with natural spoken joins (", and", ", so", ", but", "because").
- Zero em-dashes, zero inflated adjectives, zero setup/turn/land beats, zero restating sentences, zero symmetrical closing pairs, zero fake typos.
- ATTENTION LOCK: Every number, hex constant, date, unit, quotation inside "...", CLI command inside backticks, and proper name MUST survive unchanged in every variant."""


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
        is_table = all(ln.startswith(("|", "![", "<")) for ln in lines)
        is_fixed = len(lines) == 1 and (
            lines[0] in fixed_set
            or bool(PLATE_CAPTION_RE.match(lines[0]))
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
                    if nxt and re.match(r'^[A-Z0-9"“(\[]', nxt):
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


def call_cli_generator(sentences, prev_context: str, model: str, generator_cmd=None, primer=None, rescue_note: str = "", timeout: int = 120) -> dict:
    cli_bin = generator_cmd or os.environ.get("SCRIBE_GENERATOR_CMD", "agy")
    prompt = (
        f"{primer or DEFAULT_PRIMER}\n\n"
        f"Context kept immediately before this paragraph:\n\"\"\"\n{prev_context[-1200:]}\n\"\"\"\n\n"
        f"{rescue_note}\n"
        "For EACH numbered sentence below, produce 4 orthogonal single-dial variants:\n"
        "  a = structure (split packed clauses or join with ordinary comma/and/but/so)\n"
        "  b = order (front-load the act, observation, or result)\n"
        "  c = cut (strip textbook setup/abstract framing; state the concrete act)\n"
        "  d = plainness (direct spoken bench voice, ordinary verbs)\n\n"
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


def save_state(work_dir: str, state: dict):
    tmp = os.path.join(work_dir, "kept.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, os.path.join(work_dir, "kept.json"))
    upto = len(state["blocks"]) - 1 if state.get("completed") else min(state["cursor_block"], len(state["blocks"]) - 1)
    with open(os.path.join(work_dir, "kept.md"), "w", encoding="utf-8") as fh:
        fh.write(render_document(state, include_tables=True, upto_block=upto))


def run_ratchet(
    source_path: str,
    work_dir: str,
    fixed_path=None,
    model=None,
    rescue_model=None,
    ranker_model_path=None,
    bar: int = 92,
    floor: int = 85,
    top_k: int = 2,
    scan_interval: float = 9.5,
    block_mode: bool = False,
    use_meter: bool = True,
    reset: bool = False,
):
    os.makedirs(work_dir, exist_ok=True)
    state_path = os.path.join(work_dir, "kept.json")
    fixed_lines = open(fixed_path, encoding="utf-8").read().splitlines() if fixed_path else []
    fixed_set = {ln.strip() for ln in fixed_lines if ln.strip()}
    src_text = open(source_path, encoding="utf-8").read()

    primary_model = model or os.environ.get("SCRIBE_MODEL", "gemini-4-hydrogen-low")
    sec_model = rescue_model or os.environ.get("SCRIBE_RESCUE_MODEL", "gemini-3.8-flash-low")

    if os.path.exists(state_path) and not reset:
        state = json.load(open(state_path, encoding="utf-8"))
        print(f"resuming {work_dir}: block={state['cursor_block']} sent={state['cursor_sent']} tries={state['tries']}", flush=True)
    else:
        parsed = split_blocks(src_text, fixed_lines)
        blocks = [b if b["kind"] == "fixed" else {"kind": "prose", "source_sentences": b["sentences"], "kept": []} for b in parsed]
        state = {
            "source": os.path.abspath(source_path),
            "fixed": os.path.abspath(fixed_path) if fixed_path else None,
            "bar": bar,
            "floor": floor,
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
    sub = SubstackClient(timeout=60, min_scan_interval=scan_interval) if use_meter else None

    def rank_for_sentence(orig, dials, bi):
        cands = [("orig", orig)] + [(k, v) for k, v in dials.items() if v and v != orig]
        ranked, seen = [], set()
        for lbl, cand in cands:
            if cand in seen or not valid_candidate(cand, orig):
                continue
            seen.add(cand)
            sdoc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=[cand])
            tail_w = " ".join(sdoc.split()[-220:])
            sc = local_ranker.score_candidate(tail_w, model_bundle=rb)
            ranked.append((sc["rank_score"], lbl, cand))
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
        var_map = call_cli_generator(rem, prev_ctx, model=primary_model)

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
            print(f"  kept locally dials={top_labels}", flush=True)
            continue

        state["tries"] += 1
        para_res = sub.scan_text(para_doc)
        para_hum = para_res["human_pct"]
        print(f"  fast-1 primary human={para_hum}% ({para_res['elapsed_s']}s) dials={top_labels}", flush=True)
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
                rmap = call_cli_generator(rem, prev_ctx, model=sec_model, rescue_note=f"Previous pass read {para_hum}% human (target {bar}%). Write plainer, direct bench prose.")
                for i in range(len(rem)):
                    for k, v in rmap.get(i, {}).items():
                        merged_map[i][f"r_{k}"] = v
                r_para = [orig if orig.strip() in fixed_set else rank_for_sentence(orig, {f"r_{k}": v for k, v in rmap.get(i, {}).items()}, bi)[0][2] for i, orig in enumerate(rem)]
                r_doc = render_document(state, include_tables=False, upto_block=bi, extra_block_idx=bi, extra_sentences=r_para)
                state["tries"] += 1
                r_res = sub.scan_text(r_doc)
                print(f"  fast-2 rescue  human={r_res['human_pct']}% ({r_res['elapsed_s']}s)", flush=True)
                if r_res["human_pct"] > best_hum:
                    best_hum, best_para = r_res["human_pct"], r_para
                if best_hum >= bar:
                    blk["kept"].extend(best_para)
                    state["cursor_block"] = bi + 1
                    state["cursor_sent"] = 0
                    save_state(work_dir, state)
                    continue
            except Exception as e:
                print(f"  rescue err: {e}", flush=True)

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
                res = sub.scan_text(sdoc)
                hum = res["human_pct"]
                if best is None or hum > best[0] or (hum == best[0] and rsc > best[1]):
                    best = (hum, rsc, lbl, cand)
                if hum >= bar:
                    break
            blk["kept"].append(best[3])
            state["cursor_block"] = bi
            state["cursor_sent"] = si + 1
            save_state(work_dir, state)
            print(f"  [b{bi}:s{si}] {best[2]} human={best[0]}%", flush=True)

        state["cursor_block"] = bi + 1
        state["cursor_sent"] = 0
        save_state(work_dir, state)

    state["completed"] = True
    save_state(work_dir, state)

    kept_md = os.path.join(work_dir, "kept.md")
    kept_txt = open(kept_md, encoding="utf-8").read()
    fd = factdiff.diff_texts(src_text, kept_txt)
    missing_fixed = [ln for ln in fixed_set if ln not in kept_txt]
    pangram_line = "skipped (--no-meter)"
    if use_meter:
        full_doc = render_document(state, include_tables=False, upto_block=len(state["blocks"]) - 1)
        fres = sub.scan_text(full_doc)
        pangram_line = f"AI {fres['ai_pct']}  assisted {fres['assisted_pct']}  human {fres['human_pct']} ({fres['words']} words, {fres['elapsed_s']}s)"

    summary = (
        f"DONE | {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
        f"model: {primary_model} (rescue: {sec_model})\n"
        f"kept_md: {kept_md}\n"
        f"tries: {state['tries']}\n"
        f"pangram: {pangram_line}\n"
        f"factdiff: {factdiff.format_diff(fd)}\n"
        f"fixed_text: {'OK' if not missing_fixed else f'MISSING {len(missing_fixed)}'}\n"
    )
    open(os.path.join(work_dir, "DONE"), "w", encoding="utf-8").write(summary)
    print("\n" + summary, flush=True)
    return summary
