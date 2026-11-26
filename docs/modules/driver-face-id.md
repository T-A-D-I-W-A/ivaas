# Driver face identification: tying a driver to a load

| Item | Detail |
| --- | --- |
| Document date | 26 November 2026 |
| Status | **Draft for design review.** Scope and architecture only. Nothing in §5 onward is built. |
| Branch | `feature/driver-face-id` (cut from `main` once this is agreed) |
| Origin | Demo meeting report §2: "facial recognition is used to associate the driver with the identified vehicle" |
| Related | [ADR 0004: controlled bays](../adr/0004-controlled-bays.md) §6; [crate-control.md](crate-control.md) §6; `ml/README.md` ("Faces"); ARCHITECTURE §2a'' |

Anything this document does not know is marked **TBC** and listed in §11. No accuracy
figure is written down before it is measured. A target the client has not agreed is
not stated as one.

## 1. Purpose

A load should say **who** took the crates, not only which truck carried them. Today the
driver comes from a badge or PIN typed at the bay kiosk. A badge can be lent, so a name
on a load does not prove that person was there. Face recognition adds a second,
independent signal.

This module does one thing: **it compares a face with the badge holder, or suggests a
driver when no badge has been scanned yet.** It does not decide, and it never changes a
count.

## 2. What exists today

The security module already contains a working face stack. It is not connected to
drivers.

| Piece | Where | What it does |
| --- | --- | --- |
| Detector and embedder | `services/pipeline/.../adapters/opencv_faces.py` | YuNet finds faces (MIT), SFace embeds them (Apache-2.0). One module for both enrolment and recognition, so threshold and embedding cannot drift apart. |
| Enrolment | `application/security.py`, `POST /api/v1/people` | One photo, exactly one clear face; only the embedding is kept, **sealed** with the platform secrets key; the photo is discarded. |
| The person record | `domain/security.py` `EnrolledPerson` | Name, employee reference, **consent reference** (required), enrolled by and when, embedding. |
| Legal gate | `FACE_RECOGNITION_BASIS` setting | Face recognition cannot be switched on until an admin records the legal basis. The gallery reaches the edge only while it is on. |
| Edge matching | `security_runner.py`, `stages/security.py` | For people standing in an armed zone: match against the gallery, three agreeing "unknown" reads raise an `unknown_face` incident. |
| Audit | `PERSON_ENROLLED`, `PERSON_REMOVED` | Who enrolled or removed whom. |
| Driver register | `domain/drivers.py` | Name, badge, PIN hash, `employee_ref`. |
| Bay kiosk | `BayKiosk.tsx`, `crate_routes.py` check-in | Badge or PIN check-in; the plate reader confirms the truck. |

## 3. Gaps

| # | Gap | Why it matters |
| --- | --- | --- |
| G1 | **No link between a driver and a face.** `Driver` and `EnrolledPerson` share only a free-text `employee_ref`. | A face match cannot name a driver reliably. A typo or reused reference attributes a load to the wrong person. |
| G2 | **No face read at a bay.** The pipeline matches faces only inside security zones, and only to raise an incident. LPR has a read, vote and post path; faces do not. | Nothing can attach a face to a session. |
| G3 | **The threshold is not ours.** `SAME_PERSON = 0.363` is SFace's published cosine threshold on the LFW benchmark, not a figure measured on our cameras, lighting or drivers. | We cannot state a false-accept or false-reject rate. |
| G4 | **Best match only.** `match()` returns the closest person and its score, not the runner-up. | A close second is the signal that a match is unsafe. Without it we cannot refuse an ambiguous face. |
| G5 | **One template per person.** A single photo is brittle across lighting, angle and glasses. | Higher false rejects, which erodes trust fastest. |
| G6 | **No version on the embedding.** If the model is replaced, old templates silently stop matching. | A model upgrade would degrade every driver with no warning. |
| G7 | **No camera that suits it.** Bay cameras are top-down or side-on for crates; a face needs a front-on view at roughly 40 px or more across the shorter side. | The best algorithm cannot fix a camera that never sees a face. |
| G8 | **No spoof resistance.** A photograph of the badge holder would match. | A lent badge plus a printed photo defeats the point. |
| G9 | **No retention or erasure design for face reads.** | A face read is personal data; keeping it indefinitely is a liability. |
| G10 | **No evaluation harness.** Crates have `ml/.../standard_check.py`; faces have nothing equivalent. | Without it nothing here can be accepted. |
| G11 | **No driver-side enrolment or review screens.** Enrolment is on the Security page by employee, not on the Drivers page. | Operators will not use a flow that lives in the wrong place. |
| G12 | **Legal review not done.** | The feature stays off in production until it is (§9). |

## 4. Principles

These come from CLAUDE.md and ADR 0004 and are not up for debate in this module:

1. **A face only ever suggests or verifies. A badge or a person decides.** The identity
   recorded on a load is never silently replaced by a face match.
2. **Never invent a number.** No match shows as "not identified", not as a score of 0.
   A camera that saw no face shows "no face seen". Accuracy is reported with its sample
   size, or reported as not measured.
3. **A face match never rewrites a count** or improves any accuracy figure.
4. **Off by default**, behind the legal basis, per tenant.
5. **Only sealed embeddings are kept** as templates. The enrolment photo is discarded.
6. **Every action that enrols, removes, overrides or accepts is audited with the user.**
   The audit write is guarded at the route; a failed audit write is logged, not turned
   into a failed request.

## 5. Two ways to use a face, and the recommendation

| | **1:1 verification at the kiosk** | **1:N identification at the bay** |
| --- | --- | --- |
| Question | "Is this the person this badge belongs to?" | "Which enrolled driver is this?" |
| Camera | Kiosk or tablet, driver facing it, cooperative | Fixed bay camera, driver not posing |
| Difficulty | Low. One comparison against one template. | High. Compare with everyone; more drivers means more chances of a wrong match. |
| Failure mode | Mismatch is flagged for a supervisor | A wrong suggestion, or none |
| Answers the meeting's ask | Partly: confirms who checked in | Fully: finds the driver without an action |

**Recommendation:** build 1:1 first, 1:N second.

- 1:1 is far more reliable and gives the audit value (a lent badge is caught) with the
  least risk. It also gives us enrolment, templates, evaluation and retention, which
  1:N needs anyway.
- 1:N is then a second consumer of the same templates, added once the evaluation
  harness can tell us whether it is good enough. If it is not, we have still shipped a
  useful feature.

## 6. Architecture

### 6.1 Flow

```
  kiosk camera ─────────────┐                      bay camera (phase 3)
  (front-on, cooperative)   │                              │ RTSP
                            ▼                              ▼
                  ┌───────────────────┐         ┌────────────────────┐
                  │ Kiosk (portal)    │         │ Edge node          │
                  │ badge scan + face │         │ detect → embed →   │
                  │ capture           │         │ vote → candidate   │
                  └─────────┬─────────┘         └─────────┬──────────┘
                            │ POST check-in               │ POST /ingest/faces
                            ▼                             ▼
                  ┌─────────────────────────────────────────────────┐
                  │ Core API: VerifyFace / RecordFaceRead            │
                  │  ports: FaceEncoder, TemplateStore, FaceReadLog  │
                  └─────────┬───────────────────────────────────────┘
                            ▼
                 Postgres (RLS):  face_templates, face_reads,
                 transactions.identity_basis        MinIO: snapshot (retention-bound)
```

### 6.2 Where code goes

Ports and adapters, as everywhere else (CLAUDE.md "Layout"):

| Layer | New |
| --- | --- |
| `domain` | `face_identity.py`: pure rules. `Template`, `Candidate`, `Verdict` (`match`, `mismatch`, `ambiguous`, `no_face`), the decision function, `IdentityBasis` |
| `application` | `VerifyDriverFace` (1:1 at check-in), `RecordFaceRead` (1:N from the edge), `EnrolDriverFace`, `RevokeDriverFace`, `FaceAccuracyReport` |
| `ports` | `TemplateStore`, `FaceReadLog`; `FaceEncoder` already exists |
| `adapters` | Postgres stores; the existing OpenCV face module stays the only embedder; HTTP routes |
| `config/container.py` | The only place that binds these |
| `services/pipeline` | A `FaceVoter` beside `PlateVoter` (cross-frame agreement), and a sink that posts reads |
| `web` | Drivers page: enrol, re-enrol, revoke; kiosk: capture and verdict; a review queue of mismatches |
| `ml` | `face_eval.py`: the harness (§7) |

### 6.3 Decision rule (pure, in `domain`)

Inputs: a probe embedding, the claimed driver's templates (1:1) or the gallery (1:N), the
tenant's threshold and margin.

- **1:1:** best similarity against the claimed driver's templates. At or above the
  threshold: `match`. Below: `mismatch`. No usable face: `no_face`. A mismatch is never
  an accusation; it sends the check-in to a supervisor.
- **1:N:** best and second-best similarity across different drivers. Suggest the best only
  if it clears the threshold **and** leads the runner-up by the margin. Otherwise
  `ambiguous` (nothing is suggested).
- **Voting:** like plates, one frame decides nothing. A read needs N agreeing frames, and
  a frame with no face is not a vote either way.

### 6.4 Data model

Both new tables carry `tenant_id` with `ENABLE` and `FORCE ROW LEVEL SECURITY` and the
`tenant_isolation` policy, or `tests/test_rls.py` fails. One statement per `op.execute`.

**`face_templates`**: one row per stored template.
`id`, `tenant_id`, `driver_id` (FK), `embedding` (**sealed**), `model_id` (which
embedder and version produced it), `consent_reference` (required), `enrolled_by`,
`enrolled_at`, `revoked_at` (null while live). Several templates per driver are allowed (G5).
Replaces the free-text join in G1. Existing `enrolled_people` rows stay for security
zones and are untouched.

**`face_reads`**: one row per read worth keeping.
`id`, `tenant_id`, `bay_id`, `camera_id`, `session_id` (nullable), `at`, `mode`
(`verify` or `identify`), `outcome`, `candidate_driver_id` (nullable), `score`,
`margin`, `votes`, `snapshot_ref` (nullable), `expires_at`. A read that found no face
records the outcome and nothing else.

**On the crate-control transaction:** add `identity_basis`
(`badge`, `badge_face_match`, `badge_face_mismatch`, `badge_face_unavailable`),
`face_score` (nullable) and `face_read_id` (nullable). The badge still names the driver;
the face only adds the basis.

### 6.5 API (draft)

| Route | Who | Does |
| --- | --- | --- |
| `POST /api/v1/drivers/{id}/face` | admin | Enrol a template from a photo or kiosk capture. Needs a consent reference. |
| `DELETE /api/v1/drivers/{id}/face/{template_id}` | admin | Revoke. Audited. |
| `POST /api/v1/bays/{id}/check-in` | kiosk | Existing; gains an optional face capture and returns the verdict. |
| `POST /api/v1/ingest/faces` | edge node | Phase 3: a voted candidate for a bay. |
| `GET /api/v1/bays/{id}/face-suggestion` | kiosk | Phase 3: the current suggestion, if any. |
| `GET /api/v1/face/accuracy` | auditor | Measured rates with sample sizes, or "not measured". |
| `POST /api/v1/face/erase` | admin | Erase one driver's templates and reads (§9). |

Responses never contain an embedding. A test asserts it, as the secrets tests do.

### 6.6 What the screen says

- Verified: "Face matches the badge holder." Shows the basis, not a percentage.
- Mismatch: "Face does not match this badge. Sent to a supervisor." No accusation.
- No camera or switched off: "Face check not run", never a green tick.
- 1:N, ambiguous: "No suggestion."
- A supervisor's accept or override is recorded with their name and a reason.

## 7. Evaluation (the figure is the product)

A new `ml/src/ivaas_ml/face_eval.py` mirrors `standard_check.py`.

1. **Data.** Enrolment photos and probe clips from **consenting volunteers**, on the
   cameras and lighting the feature will use, split by day. Liquid staff at the HQ and
   Borrowdale pilot sites are the natural first set. No customer driver data is used
   for evaluation without written authorisation.
2. **Measures.** False-accept rate and false-reject rate at the chosen threshold, each
   with a 95% interval and the sample size, for 1:1; plus top-1 accuracy and
   wrong-suggestion rate for 1:N, as the gallery grows.
3. **Threshold.** Chosen from the measured curve, per camera type, not copied from LFW.
   The operating point favours **few false accepts**: a false reject costs a supervisor a
   glance; a false accept lets a lent badge through.
4. **Reporting.** `GET /api/v1/face/accuracy` shows the same figures live: reads,
   verified, mismatched, no-face, and how many mismatches a person overturned. A tenant
   with too few reads sees "not enough reads to measure".
5. **Targets.** Not set here. They are the client's to agree (§11, Q5) and are written
   in only after a first measured run.

## 8. Risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| Photo or screen shown to the camera | A lent badge passes | State it honestly. Cheap checks first (several frames with natural movement, depth or blink if the camera allows). Do not claim liveness we have not tested. A mismatch or doubt always goes to a person |
| Poor light, caps, masks, angle | False rejects, so drivers lose trust | Several templates; kiosk with a lit, front-on camera; a clear "try again", then fall back to badge and PIN |
| Bias across skin tones and ages | Unequal error rates | Evaluate by subgroup where sample sizes allow, and report where they do not. A subgroup too small to measure is reported as "not measured", not as fine |
| Gallery growth in 1:N | More wrong matches | Margin rule; per-bay candidate list (drivers expected today) instead of the whole tenant |
| Model replaced | Old templates stop matching | `model_id` on every template; re-enrol prompt; never compare across models |
| Biometric data leak | Serious, hard to undo | Sealed embeddings, no photos, RLS, no embedding in any response or log, short snapshot retention |
| Scope creep | Face becomes surveillance | Out-of-scope list (§10), enforced in review |

## 9. Privacy and legal

A face is **biometric personal data**. Zimbabwe's Cyber and Data Protection Act applies
and POTRAZ is the authority (`crate-control.md` §6). That review belongs to the client
and Cassava. It is not an engineering decision, and **the feature is not switched on in
production until it is done.**

What the design provides so the review has something to approve:

- Off per tenant until a legal basis is recorded (existing `FACE_RECOGNITION_BASIS`).
- A consent or lawful-basis reference on every template, as a required field.
- Templates only, sealed; photos discarded at enrolment.
- **Retention:** a face read expires (`expires_at`); the period is **TBC** with Legal. A
  sweep deletes expired reads and snapshots.
- **Erasure:** revoking a driver, or deactivating them, removes their templates and
  reads; `POST /face/erase` does it on request. Audited.
- **Access:** reading face reads and snapshots is limited to supervisor roles and is itself
  audited.
- **No secondary use:** reads are not used to train models, share with other tenants or
  build watchlists.
- Data stays in the customer's environment where they host on premises.

Engineering can build and test behind the switch, using volunteers who have given
written consent, while the review runs.

## 10. Out of scope

- Recognising anyone not enrolled, watchlists, or blacklisting individuals.
- Age, gender, emotion or any other inference from a face.
- Attendance, retail customer recognition or staff monitoring.
- Third-party cloud face APIs. Faces are processed in the deployment.
- Replacing the badge. A face never becomes the only identifier in this module.

## 11. Open questions

| # | Question | Needed for |
| --- | --- | --- |
| Q1 | Is there a kiosk or tablet with a usable front camera at the bay, or must we add one? | 1:1 phase |
| Q2 | Does the plate camera or any bay camera ever see the driver front-on, through a windscreen or at the door? | 1:N phase; may rule it out |
| Q3 | How many drivers per tenant and per bay per day? | Gallery size and margin |
| Q4 | Who may enrol drivers, and where is each driver's consent kept? | Enrolment flow |
| Q5 | What false-accept and false-reject rate would the client accept? | Acceptance |
| Q6 | Retention period for face reads and snapshots | Legal |
| Q7 | What happens on a mismatch: block, flag, or note only? | Supervisor workflow (same as crate-control C4) |
| Q8 | Does the review allow face for drivers at all, and on what basis? | Whether production use is possible |
| Q9 | Is a stronger embedder needed, and is a permissively licensed one available? | Model choice. Avoid models whose weights are non-commercial |

## 12. Delivery slices

Each slice is a pull request, cut from `main`, and leaves `main` green (`make test`).

| Slice | Output | Depends on |
| --- | --- | --- |
| F0 | This document agreed; Q4, Q6, Q8 sent to Legal | Review |
| F1 | `face_eval.py` harness and a volunteer dataset; first measured rates | Volunteers, consent |
| F2 | Domain rules, `face_templates` migration with RLS, enrol and revoke, tests, audit | F0 |
| F3 | 1:1 verification at check-in, `identity_basis` on the transaction, kiosk and supervisor screens | F2, Q1 |
| F4 | Accuracy endpoint and screen; retention sweep; erase | F3 |
| F5 | Pilot at Liquid sites with consenting staff; threshold chosen from measured data | F1, F4 |
| F6 | 1:N: `FaceVoter`, `/ingest/faces`, `face_reads`, suggestion at the kiosk | F5 shows it is good enough, Q2 |

**Definition of done for any slice:** `make test` and `make lint` pass; a test pins what
is refused as well as what is accepted; no embedding in any response, log or export; the
screen says "not measured" where there is no data; verified inside the built image with
`docker compose exec api grep …`.

## 13. Interaction with other work

- **Migrations.** This branch and the NFL branch both add one. Take `0031` here and
  `0030` for NFL, and rebase onto whichever merges first (alembic needs a single head).
- **Shared files.** `schemas.py`, `container.py`, `ARCHITECTURE.md` and
  `web/src/api/types.ts` are touched by both; keep changes in separate regions and rebase
  often.
- **Crate control.** Face ties into the transaction written by `feature/crate-control`
  (already on `main`). No change to its counts.
