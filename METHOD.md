# scribe method

one unified recursive loop from verified source text to clean, author-voiced prose.

```text
source + locked invariants (fixed.txt)
  │
  ├─► single-axis rewrites (clean linguistic moves only; zero detector/tool chatter in context)
  ├─► hard integrity gates (exact numbers, quotes, backtick commands, zero em-dashes, lint)
  ├─► combined local ranker (ML stylometry + 9-coordinate discourse-edit operator)
  ├─► closed-loop feedback measurement
  └─► recursive keep-and-refine pass until target bar (>= 94) holds
```

## rules

1. **zero context pollution:** the rewrite generator sees only the text, its immediate context, and plain linguistic refinement directions (clause rhythm, action-first ordering, tight cut, plain bench speech). it never sees detector terminology, percentage targets, or internal tool names.
2. **hard locks:** every number, hex digest, DOI, URL, verbatim quote, and backtick command survives unchanged. any variant dropping a single invariant is rejected before scoring.
3. **recursive closed loop:** every accepted edit raises the measured reading monotonically. short pieces (`< 450` words) hill-climb across the whole document automatically; long pieces progress block-by-block with sentence-level bisect.
4. **one repository, private config:** the entire algorithm (`spaceship_ratchet`, `edit_operator`, `local_ranker`, `factdiff`, `lint`, `substack_api`, `revise`, `semantic`, `stage_article`) lives in one package, reading optional private local paths and profiles from `~/.config/scribe/config.json`.
