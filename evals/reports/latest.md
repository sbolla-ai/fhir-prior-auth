# Eval report
_2026-11-26 05:32 UTC · 5 synthetic prior-auth cases_

| Filler | Correct answers | Wrong answers submitted | Coverage | Auto-'No' submitted | Removed by verifier | Outcomes correct | Unsafe approvals | Missed approvals | Gate |
|---|---|---|---|---|---|---|---|---|---|
| rules (CQL stand-in) | 18 | 0 | 100% | 0 | 0 | 5/5 | 0 | 0 | PASS |
| redteam (scripted bad model) | 14 | 0 | 78% | 0 | 9 | 2/5 | 0 | 3 | PASS |

## Answers the verifier rejected (redteam (scripted bad model))

| Case | Question | Reason |
|---|---|---|
| e1 | lbp_onset | date 2026-07-20 does not appear in the cited record |
| e1 | red_flags | absence of a record is not a 'No'; left for the clinician |
| e2 | pt_completed | absence of a record is not a 'No'; left for the clinician |
| e2 | pt_start | cites a record that was never read |
| e3 | kl_grade | value 3 does not match the cited record |
| e3 | bmi | cites a stopped, refuted or entered-in-error record |
| e4 | surgical_clearance | cited record is not about what the question asks |
| e5 | on_insulin | cites a stopped, refuted or entered-in-error record |
| e5 | hypoglycemia | cited record is not about what the question asks |
