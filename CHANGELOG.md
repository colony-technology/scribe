# Changelog

## v0.2.0

- Semantic graph and supported completion are the default writing method.
- Paired voice calibration, whole-piece realization, independent semantic review and protected facts.
- Preserve historical ratchet jobs; classification readings are separate observations.
- Include the editorial revision module used by the CLI.

## v0.1.0

- Initial public release of scribe.
- Zero-dependency stdlib Substack draft, image upload, and direct Pangram meter client (`scribe scan`, `scribe stage`).
- Four-dial single-axis Spaceship steering ratchet with crash-proof per-block/per-sentence checkpoints (`scribe run`).
- Hard editorial integrity gates: numeric `factdiff`, verbatim quote lock, backtick command lock, slop/frame linter, and corpus overlap check (`scribe lint`, `scribe overlap`, `scribe factdiff`).
- Local stylometric burstiness and optional scikit-learn TF-IDF candidate pre-ranker (`scribe rank`, `scribe train`).
- Environment self-diagnostics (`scribe doctor`) and pre-release cleanliness gate (`scripts/check-release-clean.sh`).
