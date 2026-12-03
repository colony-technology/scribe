<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/mark-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/mark.svg">
  <img alt="scribe" src="assets/mark.svg" width="112">
</picture>

# scribe

author-voiced writing pipeline for technical prose, articles, replies and announcements.

The meaning determines the construction. Extract the propositions, order their dependencies, complete supported relations, contract framing, resolve the language and realize the author’s cadence. Spaceship steers local changes; the meter supplies descriptive feedback.

Read [METHOD.md](METHOD.md) for the governing transformation. All new `scribe run` jobs use semantic-v1. Existing ratchet jobs can resume with `--legacy`.

## install

### linux / macos

```bash
curl -fsSL https://raw.githubusercontent.com/colony-technology/scribe/main/install.sh | sh
```

inspect first:

```bash
curl -fsSLO https://raw.githubusercontent.com/colony-technology/scribe/main/install.sh
less install.sh
sh install.sh
```

pin a release:

```bash
SCRIBE_VERSION=v0.1.0 sh install.sh
```

from source:

```bash
git clone https://github.com/colony-technology/scribe
cd scribe
./install.sh --from-source
```

## start

```sh
scribe doctor
scribe run --source article/source.md --fixed article/fixed-text.txt --evidence article/evidence.json --work-dir article/work
```

`--evidence` is optional and maps source identifiers to verified excerpts. `--fixed` protects exact lines. `--voice` accepts author-approved paired examples, otherwise the local profile is used when present. Inspect `proposal.json`, `review.json` and `semantic-state.json` in the job. `kept.md` is produced only after the source-preservation gate and separate semantic review pass. That output is ready for author review.

```sh
scribe lint article/work/kept.md
scribe factdiff article/source.md article/work/kept.md
```

`scribe rank` and `scribe scan` are separate observations. `scribe revise` retains manual editorial revisions. `scribe stage` creates unpublished drafts; Scribe never publishes automatically.

## environment

pass credentials through your secret loader at runtime. never commit them to a repository.

```text
variable                   purpose
──────────────────────────────────────────────────────────────
SCRIBE_SUBSTACK_PUB        publication subdomain (example: yourpub)
SCRIBE_SUBSTACK_EMAIL      account email for direct api login
SCRIBE_SUBSTACK_PASSWORD   account password for direct api login
SCRIBE_SCAN_DRAFT_ID       private draft id used as the meter scratchpad
SCRIBE_GENERATOR_CMD       cli generator binary (default: agy)
SCRIBE_MODEL               primary steering model
SCRIBE_RESCUE_MODEL        secondary cross-family rescue model
SCRIBE_BRAND_LOWERCASE     optional comma list of lowercase brand names to enforce
```

## doctor

```bash
scribe doctor
```

```text
python < 3.10             install python 3.10 or newer
generator not found       install your cli model runner or set SCRIBE_GENERATOR_CMD
substack env missing      load SCRIBE_SUBSTACK_* through your secret runner for scan/stage
sklearn not installed     core pipeline works; install scikit-learn only for local ml ranking
```

## test

```bash
python3 -m unittest discover -s tests -v
scripts/check-release-clean.sh
```

## method

see [METHOD.md](METHOD.md) for the exact repeatable operating procedure (short replies vs long articles, fixed-text locking, 4-dial steering, local ranking, direct meter pacing, and read-aloud rules).
