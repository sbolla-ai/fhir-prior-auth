# Portfolio text for sbolla.dev

**Card**

> **Electronic Prior Auth over FHIR** · Side project · Healthcare
> A reference flow on the HL7 Da Vinci standards CMS recommends (CRD, DTR, PAS), where AI fills in the payer's documentation from the chart, every answer cites its evidence, a clinician signs, and the payer never auto-denies.
> Stack: Python, FHIR R4, Da Vinci CRD/DTR/PAS, CDS Hooks, SMART scopes, Claude API, pytest gates
> Result: a scripted bad model made 9 realistic documentation mistakes; the verifier rejected all 9. Errors cost 3 delayed approvals and 0 wrong ones.

**Full case study**

- **Problem:** Payers must stand up FHIR Prior Authorization APIs under CMS-0057-F, but electronic submission only helps if the documentation is right. Auto-fill that guesses creates denials and audit risk.
- **What I built:** CRD (order-sign) → DTR ($questionnaire-package) → auto-fill (rules first, the role CQL plays, then the model for gaps) → a verifier that checks every answer's evidence, status, subject, dates and numbers → clinician attestation → PAS (Claim/$submit) → ClaimResponse with X12 306 A1/A4. Reuses the governed FHIR layer from my FHIR Chart Agent.
- **Key decision:** a boolean can only be auto-filled "Yes". No record of physical therapy is not a "No"; that's the clinician's answer.
- **Finding:** when the AI is wrong, the system fails toward a human: 3 delayed approvals, 0 wrong approvals.
- **Honest limits:** payloads follow the guides' shape but aren't profile-validated yet; no CQL engine or X12 conversion; synthetic cases.

**Interview story (30 seconds)**
"Most auto-fill demos optimize for how many fields they fill. I optimized for what happens when the model is wrong. In my evals, a deliberately bad model's errors cost three approvals that went to human review instead, and zero wrong approvals. The rule that made the biggest difference was simple: the system can say 'yes, here's the evidence', but it can never say 'no' just because a record is missing."
