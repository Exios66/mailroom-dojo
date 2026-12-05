# Review gateway (an MCP server for the review desk): design

> **Amended 2026-12-04** by `docs/plans/2026-12-04-mailroom-mcp-gateway-design.md` (PR #44, on
> `main`), which widens this gateway to the pipeline, scoring and archive layers and adds stage
> contracts. It keeps the review tools of section 2 unchanged (its section 4.1): where the two
> documents differ on the review tools, this document wins until the owner decides. Both are
> tracked on the MCP gateway roadmap tracker, #37. See `docs/plans/README.md` for what is current.

**Decision records:** none yet.

Status: **draft, not approved.** The owner settled hosting, access control, the privacy boundary
and the project's scope on 2026-12-03 ("Owner decisions" below); section 10 lists what is still
open. Nothing is built.
Serves R1 (less human review, every decision auditable), R2 (field corrections feed the
extraction scores), R6 (human decisions become label snapshots), R9 (one more surface on the
desk's Python API, no new truth) and R10 (model comparisons read from the record and the Dojo).

Builds on the review desk (`docs/plans/2026-11-18-review-desk-plan.md`, ADR-0008) and, for the
threshold it lists against, the threshold method (`docs/plans/2026-12-03-threshold-method-design.md`).
Next step: settle the remaining questions in section 10, prototype the tool shapes, then turn
this into a build plan with tasks.

## Owner decisions (2026-12-03)

These are the owner's decisions, paraphrased. Where an older sentence below disagreed, it was
changed to match.

1. **A separate project, built in parallel.** The gateway is its own project beside the desk, not
   a desk task. It serves three kinds of caller: the agents inside the pipeline, the humans who
   review, and maintainers. It is the one place that offers the workspace's tools, resources and
   utilities to all three.
2. **Hosting: one shared server.** Reached over Streamable HTTP, and deployable through Docker
   Compose or on Modal. A local stdio server is not the target (it may still exist for tests).
3. **Access: teams with permission levels.** Callers belong to designated teams; each team has a
   permission level. Keys follow strict rules, with a written procedure for the whole credential
   cycle: issue, rotate, revoke, audit and upkeep. A hosted identity provider (Clerk was named)
   may be the auth layer if that is the shortest path.
4. **Content: by team.** A team designated for full access gets the gateway's full capabilities,
   document content included. The core functions and modules are open to agents as a matter of
   routine.
5. **Human review belongs to the gateway.** The human review layer fits directly into the
   gateway and the server's human review module; the gateway's review tools are the desk's
   actions, not a copy.
6. **Placement by efficiency.** Use the desk extra plus launcher composition if that bundles best
   with processes already running; otherwise the gateway gets its own package. Section 1 gives
   the recommendation that follows from decision 1.
7. **The sandbox CLI.** The gateway should be easy to reach from the core `sandbox` CLI of the
   original pipeline. That is a change in `local-mailroom-sandbox`, made there (section 1).

## Intent and why

The desk will have a CLI and an HTTP API (desk tasks D4 and D5) and later a web desk and a TUI
(D6, D7). Each of those is a client someone has to open. Reviewers on this project already work
through their own agents: Claude (Claude Code or the Claude apps), Hermes Agent, Cursor and the
like. The gateway is a Model Context Protocol (MCP) server in front of the desk, so a reviewer can
say to their own agent "give me the next low-confidence document", see the extraction and the
model's confidence, and approve or correct it, without a separate review app. Field corrections
flow back, through the desk's existing export, as labelled data for the next evaluation round.
Only fields the reviewer confirmed or corrected count, and class decisions (`reclassify`) are not
exported until the labels package has a class layer (desk plan, "Decisions become label
candidates").

Why an MCP server and not a skill, a plugin, a local script or a prompt:

| Option | What it would give | Why it falls short here |
|:--|:--|:--|
| A skill or prompt | Instructions for one agent | Carries no live state; each reviewer's copy drifts; nothing to authenticate or log |
| A plugin for one client | A good experience in that one client | Locks review to one vendor's agent; every client needs its own |
| A local script | Simple, scriptable | Needs a checkout and the record on the reviewer's machine; no shared queue, no central auth |
| **An MCP server** | One server every MCP client can use | The cost: a server to host and secure (section 10) |

The three reasons that decide it:

1. **Any client.** One server works from every MCP-capable agent; reviewers keep the tool they use.
2. **Live pipeline state.** Tools read the queue, cases and scores from the run record as they are
   now, not from a copy.
3. **One place for auth, logging and rate limits.** Every call passes one choke point that maps
   a credential to a registered caller and its team, records who did what in the document's hash
   chain, and caps paid work.

## Goals

1. A reviewer working in any MCP client can claim the next case in a queue, read what the desk
   shows (classification, extraction, confidence, the causes that parked it, evidence), and
   resolve it (approve, correct, reclassify, reject), with the same rules as the desk's CLI and
   HTTP API.
2. Every gateway action is a desk action: the same `review` and resolution events, the same
   `human_correction` blob, the same reviewer identity. The gateway keeps no durable state of its
   own (ADR-0001, ADR-0008); what it holds in memory (rate counters, open MCP sessions) is never
   the truth and can be lost on restart without losing a decision.
3. Field corrections reach the labels through the desk's export (the Python API
   `Desk.export_labels` is on `main`; the `desk export-labels` command is desk D4, not built),
   then a review snapshot. They enter scoring as silver; only a later signed gold gate round can
   make a cell gold (section 3). Class decisions wait for the labels class layer, as in the desk
   plan.
4. Read-only views of model quality on demand: per-document classification with its confidence,
   the list of documents below the review threshold, and a paired comparison of two models on a
   batch.
5. Every call is authenticated, logged with our own tokens only, and rate-limited; paid work goes
   through the launcher's spend gate.
6. Pipeline agents and maintainers use the same server for the core functions their team's
   permission level allows (owner decisions 1 and 4), under the same auth, logging and limits.

## Non-goals

- A second review desk. Queue logic, policy, leases and validation stay in `mailroom_desk`; the
  gateway only translates MCP calls into desk calls.
- Replacing the CLI, HTTP API, web desk or TUI. The gateway is one more surface beside them.
- Letting an agent resolve a review case on its own. Agents call the core functions as routine
  (owner decision 4), but a resolution the record marks as human needs a human; an automated
  reviewer is a pipeline node with its own causes, not a desk reviewer (section 7).
- Changing thresholds. The gateway reads them; `dojo fit` sets them.
- Rebuilding the sandbox. It keeps its own framework; its `sandbox` CLI only gains a way to
  reach this server (owner decision 7).

## Anti-goals (a failure even if it works)

- A decision recorded as human that no human looked at.
- Document text, extracted values or a model's free text in a log line or an event payload.
- A paid model call started by a tool without the spend gate.
- Durable gateway state (a queue, a cache of decisions, an assignment table) that can disagree
  with the record.
- A tool that names a provider or a model in code; models are named only in the run spec and
  client profile.

## 1. Where it lives

The review tools need only the desk. The classify and compare tools need the engine and the Dojo.
The Dojo never imports the desk, and the engine imports neither, so only the launcher (which may
import every package) can compose all of them (README, "Package boundaries").

The owner left placement to whichever bundles best (decision 6). Because the gateway is now its
own project serving agents and maintainers as well as reviewers (decision 1), the recommendation
is the second form below, `packages/gateway/`: a server with its own teams, keys and deployment
is more than a desk extra. The first form is kept as the fallback. For the owner to confirm:

- **Review tools** as an optional extra of the desk, `mailroom_desk.mcp`, beside the planned HTTP
  API extra (D5), calling the desk's Python API (`Desk.queue`, `Desk.case` and the D2 actions).
- **The server** composed by the launcher (`mailroom-launcher gateway serve`, after the launcher
  exists), which mounts the desk's review tools and adds the classify and compare tools from the
  engine and the Dojo.

Alternative: a new package `packages/gateway/` that imports the desk, the Dojo and the engine. It
would need its own line in the boundaries table and in the layout map; the launcher-composed form
needs neither.

Either way the server only needs a record root, the client profile and the run spec, so it fits
every launch path in R5: one shared server over Streamable HTTP, as a Compose service sharing
the record volume or as a Modal app (decision 2).

**The sandbox CLI (decision 7).** The `sandbox` CLI lives in `local-mailroom-sandbox`, which this
repository never patches. What this workspace owes it is a stable server address, the tool
contract and a credential procedure; the command that connects to the server is a change made in
the sandbox repository, in its own PR.

## 2. Tools

MCP tools return typed results (structured content with an output schema). Inputs are
references (run id, document hash, queue name, case version) except where the reviewer writes:
corrected values, evidence quotes and notes. Those are free text, and they go only into the
`human_correction` blob, never an event payload or a log line.

### Review tools (the desk's Python API; desk D2 and D3 are on `main` since #18; D4 and D5 are not started)

| Tool | Input | Output | Desk call | Writes? |
|:--|:--|:--|:--|:--|
| `review_queue_summary` | `queue?`, `run_id?` | counts by queue, priority and cause; oldest SLA due | `Desk.queue` | no |
| `review_list_below_threshold` | `run_id?`, `class?`, `limit` (capped) | cases whose causes include a low-confidence cause, with the cause, priority, SLA due and the `confidence_hint` read from the enqueue event | `Desk.queue`, then each case's enqueue event | no |
| `review_next` | `queue`, `lease_minutes?` | one claimed case (see `review_case`) and its lease expiry, or "queue empty" | `Desk.queue`, then claim (D2) | yes (`claim`) |
| `review_case` | `run_id`, `doc_id` | class and subclass, the extraction by field, per-field and routing confidence, the causes, evidence quotes (capped), the version chain by blob role, `case_version` (the case's `head_seq`) | `Desk.case`, case view (D3) | no |
| `review_resolve` | `run_id`, `doc_id`, `case_version`, `resolution` (`approve_as_is`, `correct`, `reclassify`, `reject`), `fields` (per-field `accept` or `correct` with value and optional evidence), `class_decision?`, `reject_reason?`, `note?` | the resolution event id and the disposition the engine will route on | resolve (D2) | yes |
| `review_release` | `run_id`, `doc_id` | the case back in its queue | release (D2) | yes |
| `review_escalate` | `run_id`, `doc_id`, reason token, `priority` | the new case state | escalate (D2) | yes |
| `review_defer` | `run_id`, `doc_id`, reason token, `until` | the new case state | defer (D2) | yes |

Rules every review tool keeps:

- Which causes count as low-confidence comes from configuration (a list in the review policy,
  for example `sorter_low_confidence`, `reviewer_low_confidence`, `triage_low_confidence`), never
  from code: the desk names no document class or pipeline node. The enqueue event records the
  causes and `confidence_hint` but not which threshold the confidence fell below; recording a
  threshold reference on enqueue is a desk follow-up if the owner wants it shown.
- `review_next` claims with a lease, so two reviewers' agents never get the same case. It skips
  cases whose `required_role` the reviewer lacks, and if a racing claim is refused it claims the
  next case. An agent that stops answering leaves a lease that expires; nothing is locked for good.
- `review_resolve` carries the `case_version` the reviewer saw. If the case moved (another
  reviewer, a reopen, an expired lease), the desk refuses with `StaleCase` and the tool returns
  the current case instead of writing.
- Fields are confirmed explicitly. "Approve as is" lists the shown fields it confirms; nothing is
  confirmed by omission (desk plan, "Decisions become label candidates").
- Corrected values are validated against the client profile's schema before anything is written.
- Refusals come back as typed MCP tool errors named after the desk's errors, never as a stack
  trace: the ones D1 has (`RunClosed`, `RunArchived`, `UnknownReviewer`, `TokenRejected`,
  `RoleNotHeld`) and the ones D2 and D3 added (`StaleCase`, `AssignedToOther`, `AlreadyResolved`,
  `InvalidCorrection` for a correction the schema refuses, `NoRegistry`, `ExportTargetExists`).

### Model tools (the engine and the Dojo; composed by the launcher)

| Tool | Input | Output | Cost |
|:--|:--|:--|:--|
| `classify_document` | `run_id` and `doc_id` of a stored document, `model_alias?` | the new run's id, then the class, subclass, routing confidence, the threshold id and value it was compared with, and the routing it would take (hand off to the specialist, or review) | one sorter call in a new launcher run: paid, through the spend gate |
| `compare_models` | `run_a`, `run_b` (stored runs) or a batch spec, `measure_ids?` | the Dojo's paired comparison: per-class accuracy and field scores with bounds, the documents where they disagree (as references), cost per document | read-only for stored runs; a new batch is a launcher run through the spend gate |
| `threshold_lookup` | threshold id | value, kind (fitted or owner-set), the fitted file's hash and the hashes of the inputs it was fitted from | none |

Notes:

- `model_alias` names an entry in the run spec's agent-to-model map (for example the current
  specialist and the current extraction gate model), never a provider or a model id in code.
- `compare_models` prefers stored runs: comparing the specialist and the gate model on the same
  batch is then a read of two records the Dojo has already scored, at no model cost. Starting a
  new batch goes through the launcher, with the spend gate and a person's own initials.
- `classify_document` works only on documents already in the record, and it never writes to the
  document's existing run: it starts a new launcher run on that one document, so the call is
  recorded with its model, prompt id and hash like every other, and a document in review is
  never touched. A sorter call alone gives the sorter's routing; whether a document would be
  archived depends on the specialist's confidence (threshold method), so the tool does not
  claim to answer that. Accepting uploaded documents over MCP is out of scope.

### Resources and prompts (optional)

- Resources: `review://queue/<queue>` and `review://case/<run_id>/<doc_id>`, the same data as the
  read tools, for clients that browse resources.
- One server prompt, `review_session`, that tells the agent how to walk a reviewer through a case:
  show the extraction and confidence, ask the human for each verdict, never resolve on its own.

## 3. Data flow for corrections

```
engine node ──(cause, e.g. sorter_low_confidence)──▶ desk.enqueue ──▶ record: review event
                                                                      │
reviewer ──▶ their agent ──MCP──▶ gateway ──▶ review_next ──▶ claim (review event, lease)
                                         ──▶ review_case ──▶ case view (blobs by reference)
                                         ──▶ review_resolve ──▶ output/decision event
                                                                 + human_correction blob
                                                                   (mailroom-desk/correction/v1)
                                                                      │
    Desk.export_labels (CLI: D4) ──▶ decisions.jsonl (mailroom-labels/review/v1,
                                            reviewer={model:"human", role:"desk:<id>"})
                                                                      │
                     labels: build_review ──▶ new review snapshot (silver: near_gold,
                                              gate: null, reviewer recorded)
                                                                      │
                     later, separately: a signed gold gate round may re-review a
                       cell blind (ADR-0012) ──▶ its import ──▶ a new snapshot, gold
                       for the cells the round covers; the desk row stays near_gold
                                                                      │
                     Dojo: scores each tier in its own rows; fit and calibration read
                       gold and ground truth only (ADR-0011)
```

- The record stays the truth. The export is derived and repeatable, exactly as the desk plan
  says; the gateway adds no step to it.
- A committed label snapshot is never edited in place; each export round makes a new snapshot.
- **Tiers.** A desk resolution is a person's review outside a signed gold gate round, so the
  export reads as silver (`near_gold`, rank `review:near_gold`, every row `gate: null`; ADR-0011
  and `mailroom_desk.export`), and the desk row itself stays `near_gold`. A cell can become gold
  only through a later signed gold gate round that re-reviews it blind and imports its own rows
  into a new snapshot (ADR-0012). Which silver cells are candidates for a round is an owner
  decision, and the rounds so far cover `dev` only (`.claude/rules/label-work.md`). The export
  does not yet refuse held-out documents: that split filter is desk D4 and must land before the
  `export-labels` command ships. The gateway, like the desk, never writes a gate block.
- **Selection bias.** Reviewed documents are mostly the low-confidence ones, so they are not a
  random sample. As silver they stay out of headline scores, fitted thresholds and calibration
  (ADR-0011). Cells a gate round later makes gold are still mostly low-confidence ones, so a
  threshold fit that reads them must account for how they were chosen. The desk's spot-check
  sample (`sampled=true`) is drawn from auto-archived documents, so it is unbiased for that slice
  only. Whether gate-promoted cells from desk-reviewed documents enter the fit's `calibration`
  set is an open question (section 10).
- **Agent provenance.** The resolution records which client the reviewer worked through, as a
  reference such as `client:claude-code` (never free text). To keep a gateway resolve and a
  direct Python resolve identical, this is an optional input of the desk's D2 resolve, not
  something the gateway adds. The MCP client reports its own name, so this is a hint, not proof.

## 4. Authentication and identity

- **Teams and permission levels (decision 3).** Every caller, human or agent, belongs to a team,
  and each team has a permission level that names the tools it may call and whether it may
  receive document content. The team table is configuration, hashed like the review policy; the
  levels themselves are open (section 10).
- **The credential cycle (decision 3)** is a written procedure, due with the build plan: who
  issues a key and to whom, how long it lives, how it is rotated and revoked, how each use is
  audited, and who reviews the list of live keys and how often. A revoked key stops working at
  once; the record keeps the events it wrote.
- **A hosted identity provider is allowed (decision 3).** If one is used (Clerk was named), it
  holds accounts and sessions only: no document content and no review data go to it, and the
  mapping from its user and organisation ids to our teams stays in our configuration. What
  identity data leaves for it is listed in section 8.
- Every review call still maps to a reviewer in `config/review/reviewers.yaml`. The desk already
  supports a hashed API token per reviewer and a strict mode that refuses unknown reviewers; the
  gateway reuses it, so desk events record `identity: "authenticated"`.
- Roles carry over: a case with `required_role: senior` can only be claimed and resolved by a
  reviewer with that role (`config/review/default.yaml`, rule `arbiter_and_conflict_to_senior`).
- The server is shared and speaks Streamable HTTP (decision 2), so the credential arrives as the
  MCP authorization spec describes (OAuth 2.1, which a hosted identity provider can serve) or as
  a bearer key mapped to the team table. Either way the token itself is never stored, logged or
  returned.
- Open mode (unknown reviewers recorded as `asserted`) stays for development and tests only.

## 5. Logging and audit

- The audit trail is the record: every claim, release and resolution is an event in the
  document's hash chain, covered by `verify`. The gateway keeps no second audit log.
- The gateway's own operational log (one line per call) holds only our tokens: tool name,
  reviewer id, run id, document hash prefix, outcome token, latency. Never document text,
  extracted values, notes or a model's free text (master design, "Failure handling").
- Tool inputs that carry a note or a corrected value go straight into the correction blob and are
  never echoed into the log.

## 6. Rate limits and spend

- Per-reviewer limits on read calls (to stop an agent loop from paging the whole queue) and on
  write calls; per-call caps on list sizes and on the text a case view returns.
- `review_next` hands out one case at a time per reviewer; a reviewer holds at most N live leases.
- Paid tools (`classify_document`, a new `compare_models` batch) check the run's spend cap through
  the launcher's spend gate before any model call, and need a person's own initials to start, as
  every paid run does. An agent could type initials itself, so the initials are collected from
  the human by the confirmation step in section 7 (safeguard 2), not taken from the tool's
  arguments. A tool never starts paid work on an agent's initiative alone. Who may approve paid
  runs through the gateway is open (section 10). A pipeline agent has no initials of its own, so
  an agent caller can never start paid work through the gateway.
- The limit values are numbers the system decides with, so they belong in the threshold registry
  as policy limits (owner-set, with reasons), not in code.

## 7. Keeping a human in the loop

An MCP client can be set to run tools without asking. A decision the record marks as human must
have had a human behind it. Pipeline agents are callers too (decision 1): an agent credential
may call the read tools and the core functions its team allows, and is refused by every tool
that writes a human decision (`review_resolve`, `review_escalate`, `review_defer`).

Proposed safeguards, for the owner to weigh:

1. Write tools (`review_resolve`, `review_escalate`, `review_defer`) ask the human to confirm
   through MCP elicitation, where the client supports it, showing the verdict per field. A client
   without elicitation gets a two-step resolve: the tool returns a summary and a confirmation
   token, and a second call with that token writes. The token is signed by the server and binds
   the reviewer, the case (`run_id` and `doc_id`), the case's `head_seq` and a hash of the
   verdicts, so the server keeps no table of pending confirmations. The confirming call is refused
   when its case differs from the token's (a `head_seq` is per document, so two cases can share
   one) and as stale when the case has moved since the token was issued.
2. Paid tools (`classify_document`, a new `compare_models` batch) use the same confirmation:
   elicitation, or a signed token bound to the reviewer, the tool and a hash of its inputs. The
   human gives the confirmation and their initials in that step, never in the tool's arguments,
   and only then does the call reach the launcher's spend gate.
3. The `review_session` prompt and the tool descriptions say plainly that the agent presents and
   the human decides.
4. The resolution records the client token (section 3), and the Dojo can report agreement rates
   by client, so a client that approves far more than the others shows up.

None of these proves a human looked. Whether they are enough, or whether some resolutions (for
example `reject`) must go through the web desk instead, is open.

## 8. Privacy

- **Content leaves through the reviewer's agent.** Whatever a tool returns (document text,
  extracted values, evidence quotes) is sent to the model behind the reviewer's own client. That
  is the main privacy boundary of this design, and it is outside the gateway's control. The owner
  decided who may receive content: teams designated for full access (decision 4). Which clients
  and model providers those teams may use is still open (section 10).
- A team without full access gets fields and capped evidence quotes, never whole documents; a
  team with full access may be served full text.
- If a hosted identity provider is used, it receives account data only (a login, an email
  address, team membership), never document content, extracted values or review decisions.
- Nothing returned carries a server path; blobs are named by reference, as in the desk's case view.
- Reviewer notes and corrections are blobs, so tombstoning a blob removes the content and keeps
  the audit event (ADR-0003).
- The repository is public: tests and examples use synthetic documents and reviewers only, and
  the reviewer registry in the repository stays an example file.

## 9. Testing

Following R8 and `docs/test-strategy-desk.md`:

- Each tool is tested over a real record directory through an in-process MCP client, never a
  mocked desk; refusals (`StaleCase`, an expired lease, a wrong role, an unknown reviewer in
  strict mode) each have a test.
- Two clients calling `review_next` on one queue get different cases, in processes, not threads.
- A resolve through the gateway and the same resolve through the desk's Python API, with the
  same inputs (client reference included), produce the same events and blob (parity test).
- A confirmation token for a case that has moved since it was issued is refused.
- A log-scrubbing test: a run of every tool with a marker string in the document and the note,
  then a check that the marker appears in no log line and no event payload.
- No real model call in any test: the classify and compare tools run against the engine's fake
  backend and stored, scored runs.

## 10. Open questions for the owner

Settled on 2026-12-03 (see "Owner decisions"): hosting (one shared server, Streamable HTTP,
Compose or Modal), the shape of access control (teams with permission levels and a written
credential cycle), who may receive document content (teams designated for full access), and that
the gateway is its own project. Still open:

1. **Placement.** Confirm `packages/gateway/` (recommended in section 1) or the desk extra plus
   launcher composition.
2. **The teams.** Which teams exist, which permission level each has, which tools each level may
   call, and which teams are designated for full content. Whether senior-only cases are served
   over MCP at all, and who may approve paid runs through the gateway.
3. **The identity provider.** Clerk, another provider, or our own hashed keys only; if hosted,
   confirm that account data may leave for it (section 8).
4. **Clients and providers.** Which MCP clients and model providers a full-access team may use
   with document content, and whether the server is reachable only on a private network.
5. **Agent callers.** Which core functions pipeline agents get as routine, and confirm that no
   agent credential may write a human decision or start paid work (sections 6 and 7).
6. **Human in the loop.** Whether the safeguards in section 7 are enough, and which resolutions,
   if any, must go through the web desk instead.
7. **Corrections in the threshold fit.** A silver review snapshot cannot enter `dojo fit`
   (ADR-0011: fitting reads gold and ground truth only). Open: whether gate-promoted cells from
   desk-reviewed documents enter it, given the selection bias in section 3.
8. **Order.** The review tools need desk D2 to D5 (D2 and D3 are on `main` since #18; D4, with the
   `export-labels` command and the held-out split filter that must land before it ships, and D5
   are not started); whether a read-only first version (summary, list, case view) ships before
   D5.

## Not verified

- The tool shapes are proposals; no MCP code exists yet.
- The desk actions this relies on: claim, release, resolve, case view and the Python export are
  on `main` (D2 and D3, #18). The `export-labels` command with its held-out split filter (D4) and
  the HTTP API with token identity (D5) are not built. The threshold method design and plan are on
  `main` (merged through #20, `8a54d80`); the registry (`config/thresholds.yaml`) is built in
  PR #61, which is not merged yet.
- Which MCP features (elicitation, structured output) each client supports today was not checked
  for this draft.
