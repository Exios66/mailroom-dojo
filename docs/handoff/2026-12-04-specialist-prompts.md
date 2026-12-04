# Hand-off: specialist prompts from the core schemas, and draft contracts for contract and merger fields

Branch `claude/project-thread-cnejpb`, on `main` after the v1 schema lineages merged (#29,
`5b481c0`). It reads those lineage files and changes none of them.

## What the owner asked (2026-12-04, summarised)

Make headway on the field contracts per document type and the subclass schemas, and build the
specialist prompts for the production deployment experiments from the trimmed core extraction
schemas only: the strongest-signal and most business-relevant fields, not the sandbox's prompts,
which asked for many weakly supported fields. File ADRs for design changes and link them to the
designs.

## What is here

- **`mailroom_labels.specialist_prompts`** and **`packages/labels/scripts/build_specialist_prompts.py`**
  (`make prompts`, part of `make check`): render one prompt per class core and per subclass from
  the effective schema lineages and `contracts.yaml`, plus the hand-written
  `config/prompts/core_v1/prompt-set.yaml`; write a manifest; `--check` fails on drift.
- **`config/prompts/core_v1/`**: 27 generated prompts (insurance claims 1 + 6 subclasses,
  correspondence 1 + 8, corporate records 1 + 10) and `manifest.yaml`. Contract and merger
  agreement wait: their cores are placeholders.
- **ADR-0018** (prompts generated from the schemas and contracts, nothing from the sandbox's
  prompts, lessons kept out, `core_v1` a candidate beside the default) and **ADR-0019** (one prompt
  per subclass, the core prompt as fallback). Both are Proposed. `docs/plans/README.md` lists what
  they would change, and the core design's section 4 carries a note.
- **Draft field contracts** for the contract and merger fields of the MAUD and CUAD design (its
  build step 4), below. They cannot go into `contracts.yaml` yet (see "Why the drafts are here").

## The fields each specialist asks for (from the v1 lineages)

| Class | Core | Subclass differences |
|:--|:--|:--|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount | none in fields; each of the six templates has its own source line for date_of_loss and claimed_amount, and property for policy_number |
| correspondence | sender, recipient, communication_date | none |
| corporate_record | entity_name, jurisdiction, effective_date | subsidiary_list asks for entity_name only (jurisdiction and effective_date excluded) |

No subclass add has passed yet. Auto `adjuster` passes the evidence checks and waits only for the
owner's sign-off (#29, now on `main`); once signed off and re-derived, `make prompts` fails until the prompts
are rebuilt, and the auto prompt gains the field.

## How it was checked

- `packages/labels/tests/test_specialist_prompts.py`: the committed set is current; each prompt
  lists exactly its effective fields in order; a subclass prompt carries only its own source line;
  an excluded field is absent; placeholder cores wait; seventeen refusals of the hand-written spec; the rendered-prompt guard (a stray field, a backtick, a provider, an expert label set); a missing core lineage; the set name against its folder; a
  field without a contract is refused; a label field lists its whole vocabulary; the drift check
  and the script's exit codes; `select_prompt` gives each document the prompt of its effective
  schema (a subclass, an exclude, no subclass, an unknown subclass, a placeholder class). Mutations that turned tests red are listed in the PR.
- No model was called. Whether `core_v1` holds or raises per-field scores against the current
  sandbox prompts is unmeasured: that needs a paired run on the same documents, which is paid and
  needs a person's initials.

## Why the drafts are here, not in `contracts.yaml`

`load_contracts` checks every field and type against the client profile. The clause features,
the three merger deal terms and `exchange_ratio` as a `ratio` are not in the profile yet (they
arrive with the MAUD and CUAD build, steps 1 and 2: vocabularies, profile fields, scorers). And
`contracts.yaml` is pinned by sha256 in every v1 lineage file, so any edit to it writes a new version
of every lineage (a re-derivation and new admission-log entries), which belongs with the change
that adds the fields. `contract.governing_law` and
`contract.effective_date` are in the profile already, so they can move in first, in the same
change that re-derives the contract placeholders.

Per the design's section 1f, the contract text below never names the expert label sets. Every
`Guess:` is the agent's inference, not a written rule; the owner or a labeling round should
confirm it before the status leaves `provisional`.

## Draft contracts: contract agreements

```yaml
  contract.governing_law:
    type: name
    what: The jurisdiction whose law governs the agreement.
    source: The governing-law clause ("governed by and construed in accordance with the laws of").
    empty: When the agreement has no governing-law clause.
    normalisation: The jurisdiction's name as written after "laws of" ("New York", "England and Wales"), without "the State of".
    lessons:
      - lesson: The governing law is not the forum. Courts, venue and arbitration seat belong to the dispute forum, even when they sit in the same clause.
        source: contract_merger_design
    open_questions:
      - "Guess: when a clause names a state and federal law together, the state is the value."
      - "Guess: \"without the State of\" is the normal form; the scorer's name matching may make it moot."
  contract.effective_date:
    type: date
    what: The date the agreement takes effect, when it states one.
    source: An "Effective Date" definition or an "effective as of" statement in the preamble or term clause.
    empty: When the agreement states no effective date of its own. A signing date alone is not an effective date.
    normalisation: ISO date.
    lessons:
      - lesson: An effective date tied to an event ("the closing", "regulatory approval") with no calendar date is empty, never a guessed date.
        source: contract_merger_design
    open_questions:
      - "Guess: an \"as of\" date in the preamble is the effective date when no separate definition exists."
```

The family clause features share one shape: type `label`, vocabulary `clause_presence: [yes,
no]`, scored exact. Only the `what` differs; the shared parts are written once here.

```yaml
  # shared by every clause feature below
    source: The clause itself, anywhere in the body, a schedule or an exhibit that forms part of the agreement.
    empty: Never empty on a whole agreement; answer no when it has no such clause. A clause that only refers to another agreement's terms counts only when it states the obligation.
    normalisation: yes or no.
    lessons:
      - lesson: Answer from what the clause obliges or grants, not from a heading; a heading with no operative text is no.
        source: contract_merger_design
```

| Field | Family (or subclass) | what |
|:--|:--|:--|
| has_license_grant | licensing_ip | Whether one party grants the other a licence to use its intellectual property, technology, marks or content. |
| has_non_transferable_license | licensing_ip | Whether a licence granted in the agreement may not be transferred, assigned or sublicensed by the licensee. |
| has_covenant_not_to_sue | licensing_ip (and franchise, proposed) | Whether a party promises not to sue over, or challenge, the other party's intellectual property or its validity. |
| has_exclusivity | channel | Whether a party must deal only with the other for a product, service or territory, or may not deal with the other's competitors. |
| has_minimum_commitment | channel, supply_chain | Whether a party must buy, sell, order or pay at least a stated amount or volume in a period. |
| has_post_termination_services | channel | Whether obligations continue after termination or expiry, such as transition help, a wind-down or a sell-off period. |
| has_insurance_requirement | supply_chain | Whether a party must hold insurance of a stated kind or amount. |
| has_renewal_notice_period | supply_chain | Whether a party must give notice by a stated time before the term ends to stop it renewing. |
| has_termination_for_convenience | services | Whether a party may end the agreement without cause, usually on notice. |
| has_revenue_profit_sharing | brand_marketing | Whether a party pays the other a share of revenue, sales or profit, including a royalty set as a percentage. |
| has_warranty_duration | distributor (proposed) | Whether a warranty in the agreement lasts for a stated period. |
| has_volume_restriction | endorsement (proposed) | Whether use is capped at a stated volume, with a fee, consent or other limit beyond it. |
| has_affiliate_license_licensee | ip (proposed) | Whether a licence granted extends to the licensee's affiliates. |
| has_joint_ip_ownership | development (proposed) | Whether intellectual property is owned jointly by the parties. |
| has_no_solicit_of_employees | strategic_alliance (proposed) | Whether a party may not solicit or hire the other party's employees. |

Open question for all of them: Guess, the model sees the whole agreement; a truncated text should
let it answer null, which the shared `empty` line does not yet say.

## Draft contracts: merger agreements

```yaml
  merger_agreement.matching_right_period:
    type: label        # scored by the planned ordinal scorer
    vocabulary: matching_right_period   # continuous, le_2_business_days, 3_business_days, 4_business_days, 5_business_days, none
    what: How long the buyer has to revise its offer after the target tells it the board intends to change its recommendation.
    source: The change-of-recommendation provision of the no-solicitation covenant (the notice to the buyer and the negotiation period before the board may act).
    empty: none when the agreement gives the buyer no such period; null when the agreement has no change-of-recommendation provision.
    normalisation: One of the listed tokens; a period of one or two business days is le_2_business_days, and a right to match any time before the vote is continuous.
    lessons:
      - lesson: Take the first period after the initial notice, not the shorter period that follows an amended offer.
        source: contract_merger_design
    open_questions:
      - "Guess: a period stated in calendar days has no token; the vocabulary may need calendar-day values or a conversion rule."
      - "Guess: the shorter re-notice period is excluded, as the lesson says."
  merger_agreement.no_shop_standard:
    type: label
    vocabulary: no_shop_standard   # strict_liability, reasonable_standard
    what: Whether the target answers for any breach of the no-solicitation covenant by its representatives, or only for failing to take reasonable steps to make them comply.
    source: The no-solicitation covenant's sentence on the target's representatives (directors, officers, advisers).
    empty: When the agreement has no no-solicitation covenant.
    normalisation: strict_liability when any representative's breach counts as the target's breach; reasonable_standard when the target must only use reasonable or best efforts, or instruct them.
    lessons:
      - lesson: The standard is about representatives; the target's own obligation not to solicit is strict in both cases and does not decide the value.
        source: contract_merger_design
  merger_agreement.fiduciary_out_standard:
    type: label
    vocabulary: fiduciary_out_standard   # inconsistent, reasonably_likely_inconsistent, breach_or_violation, none, other
    what: The test the target board must meet before it may change its recommendation on fiduciary grounds.
    source: The change-of-recommendation provision (the board's determination about its fiduciary duties).
    empty: none when the agreement lets the board change its recommendation without a fiduciary test, or never; null when it has no change-of-recommendation provision.
    normalisation: inconsistent ("would be inconsistent with"); reasonably_likely_inconsistent ("would reasonably be likely to be inconsistent with"); breach_or_violation (any wording of "would breach" or "would violate"); other for any other stated test.
    lessons:
      - lesson: Read the test for a change of recommendation, not the one for terminating to accept a superior offer; they can differ in one agreement.
        source: contract_merger_design
  merger_agreement.exchange_ratio:
    type: ratio        # planned ratio scorer, strict
    what: The number of the buyer's shares paid for each target share.
    source: The conversion provision ("converted into the right to receive ... shares").
    empty: When the consideration includes no stock, or the ratio floats with a price and the agreement states no fixed number.
    normalisation: A plain decimal as stated (0.4512), never a fraction, a price or a percentage.
    open_questions:
      - "Guess: a ratio with a collar has its stated base ratio as the value."
```

Source id `contract_merger_design` is the 2026-12-04 merger and contract design in `docs/plans/`,
to be added to `contracts.yaml`'s `sources` when the drafts move in.

## Not done, on purpose

- No change to `contracts.yaml`, the lineages, the selection or the profile (reasons above).
- No contract or merger agreement prompt: their cores are placeholders.
- No labeler or reviewer prompt generator (gold gate plan, step G5 and section 4b). It can reuse
  `specialist_prompts.render_prompt`'s field lines with the lessons added.
- The sandbox copy of `core_v1` (its own repository; needs the owner's go-ahead).

## Next

1. Owner: review ADR-0018 and ADR-0019, and the subclass descriptions in `prompt-set.yaml`
   (written from names and contracts, not documents).
2. Before pushing: merge `origin/main` again if it moved, and re-run the gates.
3. With the MAUD and CUAD build steps 1 to 3: move the drafts into `contracts.yaml`, re-derive,
   add `contract` and `merger_agreement` to `prompt-set.yaml`, run the builder.
4. A paired run, `core_v1` against the current default, per class, with a person's initials.
