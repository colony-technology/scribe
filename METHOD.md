# method

how scribe turns a verified technical draft into clean, author-voiced prose without slop, drift, or guesswork.

```text
METHOD
──────────────────────────────────────────────────────────────

clean draft (makes sense first)
       │
       ├─► fixed-text.txt        lock citations, urls, quotes, captions
       ├─► scribe lint           strip framing, bold lead-ins, hedges, em-dashes
       ├─► 4-dial steering       push one axis per variant (a/b/c/d)
       ├─► hard integrity gates  exact factdiff + quote/command/brand lock
       ├─► local ranker          score voice proximity & burstiness locally
       └─► direct meter check    calibrate with 9.5s pacing; read aloud last
```

## 1. start from a draft that already makes sense

never feed a pile of raw prompts, copied chat logs, or pasted past messages into the ratchet.

1. write the short, plain draft first from verified receipts.
2. trim loose adjectives, bold paragraph lead-ins (`**How it works.**`), staged contrasts (`not X, but Y`), and textbook framing before running the engine.
3. never copy-paste the author's previous messages into a new piece.
4. put structured comparisons (4+ parallel rows) into a clean markdown table rather than a repetitive bullet list.

## 2. freeze every invariant in `fixed-text.txt`

before steering, lock every line that must survive byte-for-byte:

```text
lock in fixed-text.txt         enforced automatically by scribe
──────────────────────────────────────────────────────────────
titles and section headers     all numbers, counts, and hex constants
citation lines and urls        every quoted string inside "..."
figure and plate captions      every cli command inside `...`
verbatim external quotes       zero em-dashes and lowercase brand names
```

any candidate variant that drops or alters a single number, quote, or command is rejected before it ever touches the meter.

## 3. single-dial spaceship steering

adapted from `chuanqisun/spaceship`. whole-draft rewrites collapse back into generic model cadence. move **one dial at a time** per sentence:

```text
dial   axis        move
──────────────────────────────────────────────────────────────
a      structure   split packed clauses or join with ordinary commas
b      order       lead with the act, measurement, or consequence
c      cut         delete setup clauses and restating closers
d      plainness   direct bench speech, ordinary verbs, zero fluff
```

## 4. two-stage selection (local ranker -> direct meter)

```text
01  primary model     generate 4 single-dial variants per sentence
02  hard filter       drop any variant failing factdiff, quote, command, or lint
03  local ranker      score surviving candidates locally (stylometry + optional tfidf)
04  fast-1 meter      scan top-ranked paragraph via direct api (min 9.5s gap)
05  fast-2 rescue     if below --bar, re-fan with secondary model family and re-scan
06  sentence bisect   if still below --bar, ratchet sentence by sentence (top-k)
07  short-piece rule  platform meter requires >= 115 words; for short replies
                      (150-400 words), pass --short-mode so every sentence
                      hill-climbs inside the full document instead of skipping
                      the opening 115 words as unread
```

use `--block-mode` for long articles (`1,500+` words) to stay fast; pass `--short-mode` for short replies, abstracts, and issue responses (`150-400` words).

## 5. exact commands

long-form article:

```bash
scribe run \
  --source article/source.md \
  --fixed article/fixed-text.txt \
  --work-dir article/work \
  --bar 92 \
  --floor 85 \
  --scan-interval 9.5 \
  --block-mode
```

short technical reply or issue comment:

```bash
scribe run \
  --source reply/source.md \
  --fixed reply/fixed-text.txt \
  --work-dir reply/work \
  --bar 92 \
  --top-k 3 \
  --scan-interval 9.5 \
  --short-mode
```

verify before staging or handoff:

```bash
scribe lint work/kept.md
scribe factdiff source.md work/kept.md
scribe scan work/kept.md
```

## 6. meter is a compass, not an oracle

- never accept a variant that sounds stilted, snarky, or unnatural read aloud just to squeeze 2 extra points on a detector.
- never introduce fake typos or broken grammar to fool a detector.
- never auto-publish or auto-post. stage an unpublished draft (or save `kept.md` + its receipt) and wait for explicit owner approval.
