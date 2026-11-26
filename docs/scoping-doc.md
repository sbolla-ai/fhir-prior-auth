# Engagement scoping: electronic prior authorization with AI-assisted documentation

_How I'd scope this with a provider organization (or a payer) in week one. The customer and bracketed numbers are placeholders for discovery data._

## Problem
Staff spend [X] minutes per prior authorization re-keying chart data into payer forms, and incomplete submissions come back pended. Payers are standing up FHIR Prior Authorization APIs for the CMS-0057-F compliance dates, which opens an electronic path, but only if documentation can be completed accurately from the chart.

## Pilot scope
| In | Out (for now) |
|---|---|
| [2–3] high-volume services with structured documentation needs | Services needing long free-text clinical narratives |
| CRD → DTR auto-fill → clinician attestation → PAS for [one payer] | Automated submission without clinician attestation |
| Evidence-cited answers; unsupported answers left for staff | Any automated denial logic |

## Success criteria
- **Integrity (gates):** 0 wrong answers submitted and 0 auto-"No" answers on a held-out set of [N] historical requests labeled by the UM team.
- **Efficiency:** documentation time per request from [baseline] to [target] minutes; share of questions auto-filled with evidence ≥ [X]%.
- **Outcomes:** first-pass approval rate up [X] points; pended-for-documentation rate down [X] points.

## Discovery questions
1. Which payers already expose CRD/DTR/PAS endpoints, and which are still on portals or X12 278?
2. Which EHR, and does it support CDS Hooks order-sign and SMART app launch?
3. Which services cause the most re-work, and why (missing PT records, imaging, BMI)?
4. Who attests documentation today (ordering clinician, nurse, PA staff), and what must they see to sign quickly?
5. Data residency and model hosting for PHI; BAA in place?

## Plan
| Week | Milestone |
|---|---|
| 1–2 | Payer endpoints + EHR integration in sandbox; label [N] historical requests |
| 3 | Rules pre-population for the top questions; model for the rest; gates in CI |
| 4–5 | Shadow mode: auto-fill runs, staff complete forms as usual, answers compared |
| 6 | Assistive mode for one service line; weekly readout on time saved and first-pass approvals |
