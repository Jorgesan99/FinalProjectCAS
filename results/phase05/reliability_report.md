# Reviewer reliability report

Primary reviewer: claude-sonnet-5-5 with rubric reviewer_v1 (status pass; first candidate meeting every target). Secondary reviewer: claude-opus-5-5.

| Candidate | Rubric | kappa overall | agreement acceptable | perturbation detection | controls stable | corrections acceptable | status |
|---|---|---|---|---|---|---|---|
| claude-haiku-5-5 | reviewer_v1 | 0.478 | 0.867 | 0.979 | 1.000 | 0.810 | below_floor |
| claude-haiku-5-5 | reviewer_v2 | 0.273 | 0.733 | 1.000 | 1.000 | 0.893 | below_floor |
| claude-sonnet-5-5 | reviewer_v1 | 0.747 | 0.983 | 1.000 | 1.000 | 1.000 | pass |

Cross-judge on 100 dev responses: weighted kappa 0.667, agreement on acceptable 0.910, mean difference of overall (primary - secondary) 0.020.
Structure bias: mean difference -0.065 for A/F and 0.093 for D (Mann-Whitney p 0.066).
Length bias: within-configuration correlation of overall with reply length r = -0.046 (p 0.050, n 1797).
