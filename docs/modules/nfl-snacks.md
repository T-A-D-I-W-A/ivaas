# NFL Snacks & Treats: product counting module

| Item | Detail |
| --- | --- |
| Document date | 9 November 2026 |
| Status | **N0 to N3 built on `feature/nfl-product-type` (26 November 2026): product types, counters, unit labels, production runs and the NFL area of the portal.** Detector, footage and the pilot are not started: they need NFL footage. Camera points as specified in June 2026; the site has not yet been surveyed. |
| Client / platform | NFL Snacks & Treats / Cassava (IVaaS, Video Analytics as a Service) |
| Branch | `feature/nfl-product-type` first, then `feature/nfl-product-counting` (§15). The old remote `feature/nfl-snacks-counting-module` is behind `main` and is not reused. |
| Related | [ADR 0002: product type, not crate](../adr/0002-product-type-generalisation.md); `docs/IVaaS_Use_Cases.docx` (UC-01 to UC-23, Bakers Inn) |

Anything this document does not know is marked **TBC** and listed in §9. No figure here
is a guess. A target that NFL has not agreed is not written down as one.

## 1. Purpose

Cassava's project sponsor asked (2 November 2026) for the NFL camera-counting engagement to be
documented as the next IVaaS module. Existing platform capabilities can support it,
and it should run alongside the Bakers Inn work, which is already in progress.

This document:
- records what NFL needs;
- maps each need to what IVaaS already does, and lists the gaps;
- sets out the questions the site visit must answer before anything is built.

## 2. Business problem

NFL produces snacks and treats and needs an independent, automatic count of product
at four points in its production and dispatch flow: a counting point, an operator
handling area, a collection/picking area and a conveyor belt. The AI count is to be
checked against a reference count, as it is at Bakers Inn. What that reference is
(production records, a manual tally, dispatch notes) is **TBC** (§9, Q2).

As with Bakers Inn, **the figure is the product**:
- a person's correction is recorded, but never improves the AI's accuracy score;
- a point that was not measured shows as "not measured", never as zero.

## 3. Stakeholders and actors

| Party | Role | Part in this module |
| --- | --- | --- |
| NFL Snacks & Treats | Client sponsor | Confirmed interest in proceeding (Oct 2026) |
| NFL Snacks & Treats | Site contact | Site-visit coordination |
| Cassava | Account management | NFL account contacts (from Oct 2026) |
| Cassava | Requirement owner | Original requirement and camera quotation request (Jun 2026) |
| Cassava | Project sponsor | Direction to build this as a VaaS module |
| Cassava | Technical adviser | Consulted through design and testing |
| Cassava | AI Solutions Engineering | Build, train, test and deploy |

The system actors are the existing scoped roles in `services/api/src/ivaas/domain/rbac.py`:
- `tenant_owner` and `tenant_admin` (NFL administration);
- `site_manager` (reconciliation, reports, corrections);
- `bay_operator`, reused here as a **line operator**: an IVaaS "bay" is any counting location, not only a loading bay;
- `auditor`, `integration`, and the Cassava platform roles;
- the edge AI pipeline, as a system actor.

## 4. Camera placement

Four Hikvision 4MP cameras, mounted **top-down** to see product from above, as
specified in the June 2026 quotation request. Each camera streams RTSP into MediaMTX
and is registered like any other IVaaS camera (UC-14, `services/api/src/ivaas/application/cameras.py`).

| # | Point | What the camera must see | Mount | Status |
| --- | --- | --- | --- | --- |
| C1 | Counting point | Each unit as it is counted, with nothing hiding it | Top-down | Specified, not surveyed |
| C2 | Operator handling area | Product being handled, and the operator's actions on it | Top-down | Specified, not surveyed |
| C3 | Collection / picking area | Units being picked or set down for collection | Top-down | Specified, not surveyed |
| C4 | Conveyor belt | Every item on the belt, across its full width, at the speed it moves | Top-down | Specified, not surveyed |

The site survey must record for each point: mount height, field of view, lighting
(including glare off packaging), the frame rate the motion needs, power and network
reach, and where the edge node sits. All are **TBC**.

## 5. Counting objectives and how IVaaS meets them

The pipeline stages that count already exist in
`services/pipeline/src/ivaas_pipeline/stages/`. Which one suits each point depends on
how product moves there, and that is not yet confirmed. The table below gives
**candidates**, not decisions.

| Point | Objective (draft) | Candidate counter | Why |
| --- | --- | --- | --- |
| C4 Conveyor | Count each item that passes | `LineCrossingCounter` (`counting.py`) | One count per tracked item crossing a line drawn across the belt. Selected per deployment in `__main__.py` when `"count"` is not `"stack"`. |
| C1 Counting point | Count units as they leave the point | `LineCrossingCounter`, or `StackCrossingCounter` (`stack_counting.py`) if units are stacked | A stacked unit carries a layer count; a single unit counts as one. |
| C3 Picking area | Count units set down for collection | `StackSettleCounter` (`settle_counting.py`) or `StackPresenceCounter` (`presence_counting.py`) | Counts what is set down and stays put, or sits in a zone long enough, not what is just carried past. |
| C2 Operator handling | **TBC:** count units, or watch for exceptions (product removed or dropped) | None chosen | Needs NFL to say what it wants from this point. |

**Two cameras on one flow.** If two cameras watch the same flow, the existing fusion
stage (`fusion.py`) removes double counts, as it does for the two Bakers Inn
chokepoint cameras.

**Speed.** A conveyor may move faster and carry denser items than a loading bay. The
tracker (`tracking.py`) and frame stride were tuned for crates on dollies. Whether
they keep up is measured on NFL footage, not assumed.

## 6. Business requirements and success criteria

These are written in the same shape as Bakers Inn's. **The targets are NFL's to set**
and are not copied from Bakers Inn.

| Requirement | Target |
| --- | --- |
| Counting accuracy, AI count against the reference count | **TBC with NFL** |
| No slowdown to production or picking | Required; how it is measured is **TBC** |
| Continuous running before acceptance | **TBC with NFL** |
| Each count is attributable to a point, a time and (if NFL needs it) a batch, shift or order | **TBC:** which of these NFL needs |
| Evidence: a clip for each disputed count | Reuse UC-13 |
| Reports: daily, plus accuracy export (PDF/Excel) | Reuse UC-09, and the accuracy export already built |

## 7. Reuse and new work

**Reused as is.** No new code; NFL is configuration:

| Capability | Where |
| --- | --- |
| NFL as its own tenant, isolated by row-level security | `domain/tenancy.py`, ADR 0001 |
| Users, roles, SSO | UC-19, `application/users.py`, `application/sso.py` |
| Camera registration and discovery | UC-14, `application/cameras.py` |
| Edge node enrolment and model rollout | UC-15, UC-16, `domain/edge.py`, `domain/ml_models.py` |
| Detect → track → count → fuse pipeline | `services/pipeline/src/ivaas_pipeline/stages/` |
| Counting sessions and reconciliation against a reference count | UC-03, UC-04, `application/sessions.py`, `application/tally.py` |
| Corrections recorded without rewriting the AI count | UC-05 |
| Evidence clips, daily reports, accuracy export, webhooks | UC-13, UC-09, UC-12 |
| Audit log of every count and setup change | `domain/audit.py` |
| Live overview and camera health | UC-17, `application/overview.py` |
| Billing and entitlements | UC-21, `application/billing.py` |

Paths are relative to `services/api/src/ivaas/` unless stated.

**New work:**

1. **A detector for NFL's products.** It is trained on labelled NFL footage through
   `ml/`, exported to ONNX, and rolled out like `models/stacks-v2.onnx`. This cannot
   start until footage exists.
2. **Product type and unit instead of "crate".** Counts, reports and the portal must
   say "packets" or "cartons" where NFL needs them to; see ADR 0002.
3. **Possibly a conveyor-rate counter.** This is needed only if belt footage shows
   that `LineCrossingCounter` cannot separate items that touch.
4. **What a "session" is at NFL.** At Bakers Inn a session is one truck load. At NFL it
   may be a shift, a batch or an order (§9, Q3). The session lifecycle is reused;
   only what opens and closes a session changes.
5. **Number plates probably do not apply.** Nothing in the June specification faces
   a vehicle, so the plate reader (UC-02) is expected to stay off for NFL.

## 8. Use cases

These continue the numbering of `docs/IVaaS_Use_Cases.docx` (UC-01 to UC-23).

| ID | Use case | Primary actor | Reuses |
| --- | --- | --- | --- |
| UC-24 | Count product on the conveyor automatically | Edge AI pipeline | UC-01 flow; `LineCrossingCounter` |
| UC-25 | Count units at the counting point | Edge AI pipeline | UC-01 flow; counter TBC (§5) |
| UC-26 | Count units set down in the picking area | Edge AI pipeline | `StackSettleCounter` / `StackPresenceCounter` |
| UC-27 | Monitor the operator handling area | Edge AI pipeline / Site Manager | TBC (§9, Q1) |
| UC-28 | Reconcile NFL's AI count against its reference count | Site Manager | UC-04; `application/tally.py` |
| UC-29 | Onboard NFL as a tenant with its product type | Platform Admin (Cassava) | UC-20; ADR 0002 |

**UC-24: Count product on the conveyor automatically**
- *Trigger:* a counting session is open for the conveyor point (C4).
- *Main flow:*
  1. The camera streams the belt to the edge node.
  2. The detector finds each item, and the tracker follows it along the belt.
  3. When an item's centre crosses the counting line, one count is posted to the API with its time and camera.
  4. Each count is recorded against the open session and the audit log.
- *Exceptions:*
  - If the camera goes silent, the gap shows as "not measured", never as zero.
  - Items that touch and are counted as one show up when the count is reconciled, not hidden.
- *Postcondition:* the session's AI count is ready to reconcile (UC-28).

**UC-28: Reconcile the AI count against the reference count**
- *Trigger:* the session closes, and the reference count is entered or imported.
- *Main flow:* as in UC-04. The difference is shown, and a Site Manager may approve
  the discrepancy. Approval records the decision and who made it; it never rewrites
  the AI count or improves the accuracy figure.

UC-25 to UC-27 and UC-29 are detailed once the site visit answers §9.

## 9. Open questions for the site visit

| # | Question | Why it matters |
| --- | --- | --- |
| Q1 | What is the unit counted at each point: packet, pack, carton, pallet? Is anything counted at C2? | Chooses the counter, and the labels the detector is trained on |
| Q2 | What is the AI count reconciled against: production records, a manual tally, dispatch notes, an ERP? In what format? | Decides how the reference count gets in (UC-28) |
| Q3 | What is one "session": a shift, a batch, an order? Who opens and closes it, or is it time-based? | Decides how the session lifecycle is driven |
| Q4 | How fast does the belt run, how far apart are items, and do they touch or overlap? | Decides frame rate, tracker settings, and whether a new counter is needed |
| Q5 | What are the mount heights, lighting and glare at each point? | Image quality, and so accuracy |
| Q6 | Where can the edge node sit, and what network reaches each camera? | Deployment |
| Q7 | Which accuracy target and acceptance period will NFL accept? | Success criteria (§6) |
| Q8 | How long are footage and counts kept, and who at NFL may see them? | Retention and roles |
| Q9 | Do any vehicles or plates come into this flow? | Whether the plate reader is used |
| Q10 | Should counts go to an NFL system (webhook or ERP)? | Integration (UC-12) |

## 10. Risks and dependencies

| Risk | Effect | Mitigation |
| --- | --- | --- |
| No footage yet | No detector can be trained, and no accuracy can be measured | Capture footage on the site visit, or as soon as cameras are up |
| Items touch or overlap on the belt | Under-counting | Top-down mount; check spacing on footage (Q4); a dedicated counter if needed |
| Packaging glare under factory lighting | Missed detections | Survey lighting (Q5); camera exposure settings |
| Site visit timing | Delays everything after it | Coordinate early with NFL's site contact |
| No agreed reference count | Accuracy cannot be reported | Agree Q2 before the pilot; until then the report says "not measured" |

## 11. Delivery phases

| Phase | Output | Depends on |
| --- | --- | --- |
| 0. This document | Agreed scope and open questions | Review by Cassava's project sponsor and technical adviser |
| 1. Site survey | Answers to §9; final camera positions | NFL's site contact |
| 2. Install and capture | Cameras streaming; labelled footage from each point | Phase 1; hardware |
| 3. Product type (ADR 0002) | Counts and reports in NFL's units | Phase 1 (Q1) |
| 4. Train and configure | NFL detector; counter chosen and configured for each point | Phase 2 |
| 5. Pilot on one point | Counts reconciled against the reference on one camera (likely C4) | Phases 3 and 4; Q2 |
| 6. Accuracy run | Accuracy over the agreed period | Q7 |
| 7. Rollout | All four points live | Phase 6 accepted |

## 12. Scope for the production-environment build

§1 to §11 describe what NFL needs. This section fixes what we build, and in what order.

**In scope**
- NFL as a tenant with its own **product type** (unit label, detector, counter), per ADR 0002.
- Counting at the four points C1 to C4, using the counters that already exist, plus one new
  counter only if footage shows it is needed.
- A **production run** as the unit that gets reconciled (§13.3).
- Reconciling the AI count against NFL's reference count, with corrections and approvals that never rewrite the AI count.
- NFL's reports, accuracy export and alerts, in NFL's units.

**Out of scope for this build**
- Plate reading (expected to be off, Q9), crate control and driver balances.
- Quality inspection, defect detection and weight estimation.
- Direct PLC or MES integration. NFL's reference count comes in by tally sheet or import first (§13.4).
- Weighbridge integration, which is a separate platform item.

**What can start before the site visit, and what cannot**

| Work | Can start now? | Why |
| --- | --- | --- |
| Product type and neutral `units` (ADR 0002) | **Yes** | It does not depend on what NFL's product looks like. Bakers Inn behaviour is pinned by a test first |
| Production-run lifecycle | Partly | Needs Q3 to finalise, but the data model can be built with a default |
| Conveyor counter | No | Needs belt footage and speeds (Q4) |
| Detector training | No | Needs labelled NFL footage |
| Reference-count import | Partly | Tally sheets exist; the format of NFL's records is Q2 |
| Accuracy figure | No | Needs a reference and an agreed target (Q2, Q7) |

## 13. Architecture

### 13.1 Flow

```
 C1..C4 Hikvision 4MP ──RTSP──▶ MediaMTX ──▶ Edge node (on NFL's site, TBC Q6)
 (top-down)                                   detect (NFL model) → track → count
                                              by the point's counter strategy
                                                    │ units crossing, with time + camera
                                                    ▼
                                          Core API (tenant = NFL)
                              product type ─ production run ─ reconciliation
                                                    │
                       Postgres (RLS) · NATS · MinIO evidence · reports · alerts
                                                    ▲
                    reference count: tally sheet (CSV/Excel) → later ERP/webhook
```

The pipeline stages and their ports are unchanged. NFL changes **configuration, a model
and a unit label**, which is what ADR 0002 decided.

### 13.2 Product type and counting point

ADR 0002 defines the product type. The design fills in the shape:

| Concept | Design |
| --- | --- |
| `ProductType` | `tenant_id`, `name`, `unit_singular`, `unit_plural`, `counter` (`line`, `stack`, `settle`, `presence`), `model_ref` (a registered ONNX model), `max_units_per_crossing`. Forced RLS and the `tenant_isolation` policy |
| Bay as counting point | A bay gets a nullable `product_type_id`. Null means the tenant default, which for Bakers Inn is "crate" |
| Counter selection | `services/pipeline/.../__main__.py` reads `counter` from the node's configuration, which the API fills from the point's product type, instead of the implicit `"count"` key |
| Ingest | The payload field `crates` becomes `units`. `crates` stays as a deprecated alias until every edge node is updated, because nodes in the field post the old shape |
| Reports | A report takes its label from the product type. Totals are **per product type**; a report never adds units it cannot add up |
| Billing | Meters named for crates are renamed neutrally, and a plan states what it measures |

A cap per crossing is kept (today 40), configurable per product type, so a detector fault
cannot post an absurd count.

### 13.3 Production run, not truck load

At Bakers Inn a session is one truck load. At NFL it is a **production run** on one point:
a shift, batch or order. The lifecycle (open, closed, reconciled, disputed, approved) is
reused; only what opens and closes it differs.

- A run is opened by a person (a button), by a schedule (shift times), or on first count
  after idle. Which one is Q3.
- `SessionDirection` is `loading` or `offloading` today. A production run has neither.
  The design adds a third value, `produced`, rather than abusing `loading`. The migration
  is one statement per `op.execute`, and the new value is covered by the contract test.
- A run holds the count per point and the evidence clip per disputed count (UC-13).
- A run with no plate and no truck is not "unidentified". The identification states in
  §2a'' do not apply, and the portal must not show them for NFL.

### 13.4 The reference count

| Phase | How it gets in | Notes |
| --- | --- | --- |
| First | Tally sheet: a person fills the workbook, uploads CSV or Excel | Already built (`application/tally.py`, `TallySheets.tsx`). The template is relabelled to NFL's units |
| Next | An import of NFL's production records, in the format of Q2 | New adapter behind the tally port |
| Later | Webhook or ERP push | UC-12; Q10 |

Whatever the source, the rule holds: the reference and the AI count are both stored, the
difference is shown, and an approval records that a person accepted it. It does not
change either count.

### 13.5 Counters per point

The §5 table stands. Decisions to make once footage exists:

| Question | If yes | If no |
| --- | --- | --- |
| Do items on the belt touch or overlap (Q4)? | Add a **rate-aware conveyor counter** behind the `CrossingCounter` port: track with motion prediction, count on line crossing, and report a confidence that falls when tracks merge | Use `LineCrossingCounter` as it is |
| Does the belt move faster than the tracker's frame stride keeps up with? | Raise the frame rate for that camera and re-tune the tracker; measure drop in count against a slowed clip | Keep the stride |
| Are C1 and C4 watching the same flow? | Use `fusion.py` to remove double counts | Count separately |

Nothing is assumed: each answer comes from NFL footage and a measured comparison with a
manual count of the same clip.

### 13.6 Detector

- Trained through `ml/` (`dataset` → `train` → `export`), registered as a model version,
  and rolled out by the edge node's model-swap, with rollback.
- RT-DETR is the starting point. RF-DETR was tried for crates and was worse on that data
  (`ml/README.md`), so the choice is measured again on NFL footage, not carried over.
- Training and held-out sets are split by whole clip and by day.
- **Footage is NFL's.** Written permission is needed before it is used to train anything
  that serves another tenant. A model trained on NFL footage is registered to NFL's tenant.

### 13.7 Isolation, security and audit

- NFL is a pooled tenant (ADR 0001). A silo is an option if NFL requires its own
  installation (`docs/SILO.md`); that is a deployment choice, not a code change.
- Every new table with `tenant_id` has forced RLS, or `tests/test_rls.py` fails.
- Changing a product type, a counter or a run's count is audited with the user.
- Nothing is reported as zero where it was not measured: a point with no camera online
  shows "not measured".

### 13.8 Hosting

An edge node with a GPU is needed on NFL's site, or on a network that reaches the four
cameras. Where uploaded footage is analysed (ADR 0003 lets that use the cluster GPU), NFL's
agreement on where their footage goes comes first. The hosting specification is a
platform item (see `docs/TICKETS.md` T-09) and is not duplicated here.

## 14. Work breakdown

Each slice is a pull request cut from `main` that leaves it green (`make test`).

| Slice | Output | Verified by | Depends on |
| --- | --- | --- | --- |
| N0 | A test that pins how Bakers Inn reads today (labels, reports, ingest shape) | The test fails if anything renames | Nothing |
| N1 | `ProductType` and bay link; `units` in the domain; `crates` alias in ingest; reports take the label; one migration with RLS | N0 still passes; `test_rls.py`; a contract test posts the old payload | N0 |
| N2 | Counter chosen from the product type; node config carries it | Pipeline tests with each counter; golden test unchanged for Bakers Inn | N1 |
| N3 | Production runs: `produced` direction, open and close by person or schedule | Session tests; portal shows no truck language for a run | N1; Q3 |
| N4 | Tally template and import in NFL's units | Existing tally tests, extended | N1; Q2 |
| N5 | Footage capture and labelling for C1 to C4 | A labelled, split dataset with counts per class | Cameras; Q1, Q5 |
| N6 | NFL detector trained, exported, registered, rolled out | Held-out AP, with the sample size; the same footage counted by hand | N5 |
| N7 | Conveyor counter, if §13.5 says so | Synthetic belt tests first; then error against a manual count of real clips | N5; Q4 |
| N8 | Pilot on one point (likely C4), reconciled against the reference | An accuracy report that says "not measured" until there is enough data | N2, N3, N4, N6 |
| N9 | Accuracy run over the agreed period; remaining points | The target agreed in Q7 | N8 |

N0 and N1 are the only slices that do not wait for NFL, and they are the ones that change
shared code. They go first, as their own branch.

## 15. Branching

| Branch | Cut from | Contains |
| --- | --- | --- |
| `feature/nfl-product-type` | `main` | N0 to N2: the refactor, safe for Bakers Inn |
| `feature/nfl-production-runs` | `main` after the above merges | N3, N4 |
| `feature/nfl-detector` | `main` | N5, N6 (mostly `ml/` and model registration) |
| `feature/nfl-conveyor-counter` | `main` | N7, only if needed |

The migration for N1 is `0030`; the face work takes `0031`
([driver-face-id.md](driver-face-id.md) §13). Whichever merges second rebases.

## 16. Risks added by the build

| Risk | Effect | Mitigation |
| --- | --- | --- |
| The rename breaks a Bakers Inn screen or report | A customer in production sees wrong wording or totals | N0's pinning test lands first; `crates` stays as an alias |
| Old edge nodes post `crates` after the rename | Counts rejected or lost | The alias, and a contract test that posts the old shape |
| A production run is shown with truck wording | Confusing, and untrue | A test on the run's screens |
| Units mixed in one total | A figure that adds packets to cartons | Totals per product type, tested |
| The counter works on a clean clip and fails in production | A figure we cannot defend | Held-out clips, error against a manual count, and "not measured" until there is data |
| NFL footage is used beyond NFL | A breach of confidence | Model registered to the tenant; written permission before wider use |

## 17. The production area of the portal (built)

NFL does not use the crate screens with other words. A tenant whose counting points have
all been given a product works in its own part of the portal; a tenant that has none works
in the crate screens exactly as before; one with both sees both. The portal decides from
the bays themselves (`web/src/api/module.ts`), not from a setting that could disagree.

| Screen | What it is for |
| --- | --- |
| Overview (`/production`, the landing page for a production tenant) | Every line: its cameras, its open run with count, rate and progress against plan, today's output. Output and accuracy per product, never added across products |
| Runs | Start a run (name, plan), close it, rename it. Filter by status |
| Reference counts | Enter the production record's figure **blind**: the camera's count is not on screen until it is recorded. Disputed runs are signed off here, with a reason, leaving both counts as they were |
| Accuracy | Per product against the target, run by run, least accurate first. Closed runs with no reference count are named as left out, not counted as correct |
| Lines & products | Create a product (unit, how it is counted), give a counting point one. Giving a point a product is what makes it a line |

What a production tenant does not see: Dashboard, Command, Balances, Crate Control, Fleet,
Drivers, Bay Kiosk, Tally Sheets, Exceptions, Daily Reports. Role names say "Line Operator".

**A run is a session** (`direction = produced`), so closing, reconciling and signing off are
the rules Bakers Inn already trusts. Migration `0031` adds its name, plan and the product it
counted as it was when it opened, so moving a line to another product cannot relabel history.

**What was done so that nothing leaks the other way**
- A run never counts backwards, whatever direction a node names.
- Runs are excluded from crates out and back, from the daily report's dispatched/returned
  and from the crate summary; the daily report carries `produced` separately.
- Overview insights judge runs by run rules. "Loads without a number plate" would otherwise
  be raised for every run, because a run never has a plate.
- The live feed, alerts, history, Live View and the two alert emails word a run as a run, in
  its own unit, and link to Reference counts.
- The sign-in panel no longer promises crates and trucks.

**Not built yet**
- Reports: the daily report's PDF and Excel do not print `produced`; there is no per-shift
  production report. Needs NFL's format (Q2, Q3).
- Tally template and import in NFL's units (N4): reference counts are typed in one by one.
- Per-product cap on a crossing: the ingest schema still caps one crossing at 40.
- Command centre, bay plan and timeline are still truck-shaped; a tenant with both lines and
  bays sees them on a line.
- Scheduled runs (a shift opens and closes itself). A run opens by a person, or on the first
  count when auto-open is on; closing is always a person.
- A detector picker on the product form (the API accepts a registered model version).
- Footage (§18) counts with the configured detector; a product's own
  `model_ref` is not yet what an uploaded video is analysed with.
- Not measured on NFL footage: the `line`, `settle` and `presence` counters have unit tests
  and nothing else until there is footage.

## 18. Footage: upload a recording instead of streaming (built)

For a demo, and for the months before the customer's own footage exists to train on, a
line can be shown a recorded video. **Footage** (`/production/footage`) takes an upload for
a line, counts it as that line's product, and writes a report in its unit with the frames
it counted on. It is the same upload and worker the crate side uses (`POST /api/v1/analysis`);
a bay with a product is analysed as that product, a bay without one as crates, exactly as
before.

| Layer | What is there | State |
| --- | --- |
| Object detection | RT-DETR / YOLO ONNX on the worker, or the cluster GPU through `HttpDetector` (ADR 0003) | Built. The only trained model is the **crate stack** model: it does not recognise a snack. A snack detector needs the customer's footage |
| Tracking | `IouTracker`, then a line-crossing counter (`analyse_units.py`) | Built, unit-tested on a synthetic belt. Not measured on real footage |

How a clip is counted: each tracked item is counted **once** as it crosses a line through
the middle of the picture, square to the belt direction the uploader chose (left to right,
or top to bottom). The line and every detector label being "the product" are assumptions of
the demo, and the report says so. A frame the detector or model cannot answer fails the
job; it never reads as an empty frame, because that would lower the count.

What is stored: migration `0032` adds one nullable `options` column to `analysis_jobs`
(product, belt direction), so a report still says "412 packets" and which way the belt ran. The job's `total_crates` field predates product types and carries the
count of whatever the unit is; the API also returns the unit.

**Not done:** nothing here has been run on NFL footage or against a person's count of it.
Reconcile an upload's number against a manual count of the same video before quoting it. A trained
detector is the route to a number the customer can rely on.
