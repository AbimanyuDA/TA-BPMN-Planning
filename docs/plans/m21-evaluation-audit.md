# M21: evaluation audit before the final book

Goal: check every thesis number against its evidence, fix what is wrong in the method or the
scoring, and rerun. No number in the book changes without a rerun.

## Findings and fixes

1. **τ pairing on redrawn drafts.** With every draft id regenerated, scenarios 02 and 09 read a
   branch added or removed as a stack dissolved and formed again: the branch is a neighbour of the
   split τ, so no exact neighbour signature fits. Fix: after exact signatures stall, pair τ of the
   same kind, stack kind, and side by Jaccard over their paired neighbours, only when both the
   predecessors and the successors overlap and the pair is mutually best and unique
   (`_match_invisible_by_overlap`). Tests: a branch added or removed in a redrawn draft, and a
   stack that really dissolved is not paired with a partial neighbour. E1-S and E2-S unchanged.
2. **Renamed and redrawn task (scenario 11).** Nothing can pair it automatically; the matcher
   already offers it as an ambiguous "place" pair. The representation experiment now also scores
   R4 after accepting the offers (`graph_tau_confirmed`), like the "with a person deciding"
   condition of E1.
3. **Judge consistency.** Audit of 560 point scores and 334 step verdicts: one point credited only
   through a step the judge called wrong (14, full, run 2, P16). Rule: a credited point needs a
   step judged `sesuai` or `wajar`, else it counts 0 and is counted under `inconsistent`.
4. **Statistics in the archive.** `e3s-score` now stores the two-sided Mann-Whitney p and Cliff's
   delta per metric (`tests`). Same p values as the book's earlier SciPy run on the old data.
5. **Judge reliability.** `e3s-judge --again` writes an independent second judgement to
   `penilaian-ulang/`; `e3s-agreement` reports exact agreement, weighted kappa for point scores,
   kappa for verdicts, and the scores and tests under the second judgement.

## Results (3 December 2026)

- Representations, regenerated ids: R4 16/16 found (was 14/16), precision 0.889 from scenario 11;
  after confirming the one offer, 88 items and F1 1.000, identical to the original ids.
- E3-S full mode: stack recall 0.771 → 0.768, F1 0.648 → 0.647; p unchanged.
- Agreement: point scores 88.9% exact, weighted kappa 0.918; verdicts 91.0% exact, kappa 0.716.
  Under the second judgement stack recall is 0.762 vs 0.316, delta 0.93.
