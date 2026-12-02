# M15: the stack evaluation in the app

E1-S, E2-S and E3-S (M14) were only in files and in the terminal. This milestone shows them on one
page, next to the E3 page, for the project the experiments ran on.

## Which project

The case study is `eval/ground_truth/simple-cuti/studi-kasus-stack/`. A project sees it when its
folder's slug is `simple-cuti` or `simple-cuti-stack` (the clean copy the E3-S planner indexes):
the slug, or the slug without `-stack`, must hold `studi-kasus-stack/`.

## Where the numbers come from

Computed on every read, as the E3 page does, so a new run shows at once:

- E1-S and E2-S: `evaluation.stacks.run_e1s` and `run_e2s` on `kunci.json`. Both are
  deterministic and take about 0.1 s, so there is no stored result to go stale.
- E3-S: the judgements in `e3s/<scenario>/penilaian/` (v2) and `penilaian/v1/` (v1), scored with
  `evaluation.e3s_judge.plan_scores`. Mann-Whitney U (two-sided, scipy) between full and generic,
  per metric, over all plans of an iteration.

The report module imports `evaluation` for this, so the scoring stays in one place. The backend
always runs from `backend/`, where both packages are.

## API

- `GET /projects/{id}/stack-eval`: case study, E1-S, E2-S, E3-S (both iterations). 404
  `STACK_EVAL_MISSING` when the project has no case study.
- `GET /projects/{id}/stack-eval/runs/{iteration}/{scenario}/{run}`: one judged plan: the key
  points with score and reason, the plan's steps with verdict and reason. Ids are checked against
  fixed patterns before any path is built.

## Page

`/projects/:projectId/eval-stack`, in Indonesian like the E3 page:

1. what is evaluated: one process, three stack kinds, the ablation; three headline numbers;
2. the case study: the three stacks and the fifteen scenarios with their expected stack changes;
3. E1-S: per stack kind and level, full against ablation;
4. E2-S: per change type, and per scenario what the ablation reports instead;
5. E3-S: headline metrics with p, per scenario, per layer, v1 against v2, and every run, which
   opens to the judge's reasons.

A card on the project page links to it, and is hidden when the project has no case study.

## Tests

- backend unit: slug lookup, run id checks, E3-S aggregation on a small folder, and the real case
  study (16 models, every τ found by both modes, kinds only by full; 15 plans per mode in v2);
- backend integration: both endpoints and the 404;
- frontend: the page renders every section from a fixture, a run opens its detail, the card hides
  on 404.
