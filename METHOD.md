# scribe | semantic method

The unit of work is the thought. Read the source, the surrounding argument and relevant author-approved pairs. Form the propositions and their dependencies before choosing words.

## transformation

S = M ∘ R ∘ C ∘ K ∘ G ∘ E

E extracts entities, propositions, evidence and qualifiers. G orders their dependency graph. K completes an implicit relationship at the point where it belongs: a direct consequence of the source, a supplied verified principle, or independently reviewed established knowledge. C contracts repetition and empty framing. R expresses the actual functional relationships. M realizes the structure in the author’s register, cadence and typography.

Preserve intended meaning, scope, numbers, names, commands, quotations and protected material. Author-approved pairs calibrate style; they do not supply facts about a different subject. A completion records its basis and conditions. For example, reversibility avoids the mandatory erasure term under Landauer’s principle; actual physical dissipation remains an engineering quantity. Keep empirical and theoretical statements distinct.

Spaceship provides local control of structure, order, contraction and wording. The meter and local ranker provide descriptive feedback. The source and the semantic relationships determine acceptance. A classifier score never certifies authorship or selects a revision. Read the full argument and retain the author's particular construction.

## execution

`scribe run --source DRAFT --work-dir JOB` runs semantic-v1 by default. Supply `--fixed FILE` to preserve exact passages, `--evidence FILE` for a JSON map from source IDs to verified excerpts, and `--voice FILE` for approved before/after pairs. A private local profile at `~/.config/scribe/voice.md` is loaded automatically if present. Select a reviewer model with `--reviewer-model`. The job retains its original, evidence, graph/proposal, independent review, and accepted prose in `kept.md` when ready for author review. A rejected proposal remains inspectable. Start a new directory when changing inputs. Existing jobs are preserved; `--legacy` resumes a historical ratchet job only.

For manual editorial work use `scribe revise`. For observations use `scribe lint`, `scribe factdiff`, `scribe rank` and, when separately requested, `scribe scan`. `scribe stage` prepares an unpublished draft. Author approval and publication remain separate.
