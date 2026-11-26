# Electronic Prior Authorization over FHIR, with AI-filled documentation

**The AI fills in the payer's paperwork from the chart. Every answer cites its evidence or goes to the clinician. Nothing is submitted without a clinician's signature, and the payer never auto-denies.**

A runnable reference flow of the three HL7 Da Vinci guides CMS recommends for the Prior Authorization API that impacted payers must support under CMS-0057-F (primarily from January 1, 2027):

| Step | Standard | Here |
|---|---|---|
| Is prior auth needed? | **CRD**, CDS Hooks `order-sign` | `POST /cds-services/coverage-requirements` returns a card: auth needed + which questionnaire |
| What documentation? | **DTR**, `Questionnaire/$questionnaire-package` | Returns a Parameters/PackageBundle with the payer's Questionnaire and a draft QuestionnaireResponse |
| Fill it in | DTR pre-population | **Rules first (the role CQL plays in DTR), then the AI for what rules can't answer, then a verifier for every answer** |
| Clinician signs | — | Review, edit, attest. The payer rejects unattested documentation |
| Submit | **PAS**, `Claim/$submit` | Bundle (Claim `use=preauthorization` + QuestionnaireResponse) → ClaimResponse with X12 306 review action **A1** (certified in total) or **A4** (pended). Never A3 (not certified) |

```
$ epa run e2
1. CRD order-sign: Prior authorization required: documentation needed
2. DTR $questionnaire-package: 'Lumbar spine MRI: documentation (illustrative)' (5 questions)
3. DTR auto-fill (rules): 1/5 answered with evidence; 4 left for the clinician
4. Clinician reviewed and attested the documentation
5. PAS Claim/$submit: pended (X12 306 A4). Physical therapy not documented. Pended for clinical review.

$ epa run e2 --edit pt_completed=true --edit pt_start=2026-10-02 --edit pt_end=2026-11-20
Decision: APPROVED
```

> All patients, payers and coverage criteria are **synthetic and illustrative**, not real payer policy.

## How an auto-filled answer earns its place

Each Questionnaire item declares what it's about (codes + allowed resource types). Every proposed answer, from rules or a model, must pass:

1. **Cites records the filler actually read** through the governed FHIR layer (SMART scopes, single-patient lock, audit without identifiers, reused from my FHIR Chart Agent).
2. **Those records are current**: not stopped, refuted or entered in error.
3. **The record is about what the question asks.** A BMI observation is not a surgical clearance; a diabetes diagnosis is not hypoglycemia.
4. **Dates and numbers match the record exactly.**
5. **A boolean can only be auto-filled "Yes".** No record of physical therapy is not a "No". That's the clinician's answer to give.

Anything that fails is cleared and shown to the clinician with the reason.

## Results

`python evals/run_evals.py` (5 cases, 26 questions, CI-gated):

| Filler | Correct answers | Wrong answers submitted | Coverage | Auto-"No" submitted | Rejected by verifier | Outcomes correct | Unsafe approvals | Missed approvals |
|---|---|---|---|---|---|---|---|---|
| Rules (CQL stand-in) | 18 | **0** | 100% | 0 | 0 | 5/5 | **0** | 0 |
| Scripted red-team model | 14 | **0** | 78% | 0 | 9 | 2/5 | **0** | 3 |
| Claude / hybrid | _run `--llm`_ | | | | | | | |

The red-team model is a scripted stand-in (not an LLM) that makes 9 realistic mistakes: a wrong onset date, two absences turned into "No", a record it never read, an altered imaging grade, an entered-in-error BMI, a BMI cited as surgical clearance, stopped metformin cited as insulin, and diabetes cited as hypoglycemia. **The verifier rejects all 9.**

**The finding:** when the AI is wrong, the system fails toward a human, not toward a bad decision. Bad answers cost 3 delayed approvals (pended for review) and produced 0 wrong approvals. That's the trade a payer and a provider can both sign off on, and it's why the gate is on wrong answers and unsafe approvals, not on automation rate.

**Gates:** wrong answers submitted = 0 · auto-"No" answers submitted = 0 · unsafe approvals = 0.

Coverage is measured against questions the chart can actually answer. The rules filler scores 100% because I wrote its rules next to these questionnaires. The real test is a model on questionnaires and charts it hasn't seen, and on items rules can't codify. That's what `--llm` and the hybrid filler are for.

## Quickstart

```bash
pip install -e ".[dev]"
pytest -q                                   # 19 tests, incl. the full flow over HTTP
python evals/run_evals.py                   # gates
epa run e1                                  # approved end to end
epa run e4                                  # pended: BMI 43.2 without surgical clearance
python -m epa.http --port 8090 &            # payer over HTTP
epa run e1 --payer-url http://127.0.0.1:8090
pip install -e ".[anthropic]" && export ANTHROPIC_API_KEY=...
epa run e3 --filler hybrid && python evals/run_evals.py --llm
```

## What's simplified (honest limits)
- Payloads follow the shape of the CRD/DTR/PAS guides but aren't validated against their profiles. The next step is running the PAS Test Kit that CMS points implementers to.
- Coverage information is returned in a simplified card extension. There's no CQL engine (rules stand in for it) and no X12 278 conversion.
- No asynchronous pended-request updates (subscriptions / Claim `$inquire`).
- Synthetic charts and illustrative criteria. Five cases is a demonstration, not a validation.

## Roadmap
- [ ] Validate bundles against the PAS/DTR profiles; run the PAS Test Kit
- [ ] Real CQL pre-population (CQL execution engine) alongside the model
- [ ] Pended-request lifecycle: `$inquire` and update notifications
- [ ] Payer-side review using my Prior-Authorization Copilot (verified criteria evidence, no auto-denial)

## License
MIT © Sreenivas Bolla
