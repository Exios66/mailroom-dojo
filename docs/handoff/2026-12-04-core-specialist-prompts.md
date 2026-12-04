# Hand-off: core specialist prompts (prompt set `core_v1`)

Branch `claude/project-thread-83eej0`, built on `claude/project-thread-tujkjj` at `1d0e6fd` (the
v1 schema lineages, before the family-layer work in progress there).

## Why

The v1 core extraction schemas ask each specialist for 3 to 5 fields. The production specialist
prompts in `local-mailroom-sandbox` (`config/prompts/`, the condensed frontrunners promoted on
2026-12-01) were written for the full schemas: each asks for 12 to 15 fields and says to return
every key, and several of their rules contradict the field contracts. The sandbox's core-only
design (its PR #603, section 7) plans a core prompt per class as step 2, after the schema-only
step 1. The owner chose (2026-12-04) that these prompts are written here, as the source, and
that the sandbox pins copies of them as its core prompt arm.

## What is here

- `config/prompts/core_v1/`: one prompt per class whose v1 core is `selected`
  (`insurance_claims_specialist.txt`, `correspondence_specialist.txt`,
  `corporate_records_specialist.txt`) and `manifest.yaml` (status `candidate`, each prompt's
  sha256 and the id and file sha256 of the core schema it is written against).
- `scripts/check_prompt_alignment.py` (`make prompts`, also in `make check`) and
  `tests/test_prompt_alignment.py`: each prompt lists exactly its schema's fields in order,
  backticks no other name but the trace keys, mentions no other profile field, names no
  provider or model, keeps the plain-text JSON request, and is pinned to the current bytes of
  its prompt and schema; a prompt on a placeholder schema, and a selected core with no prompt,
  both fail.

The wording follows the field contracts (`contracts.yaml` 2026-12-04.6, draft PR #24), written in
our own words. Field rules are per template where the contract has them (`by_subclass`). The
prompts say to return exactly the keys of the JSON schema sent, so a subclass that excludes a
field (corporate `subsidiary_list`: `jurisdiction`, `effective_date`) needs no prompt of its own.
No subclass has an add-on in v1.

## Not built, on purpose

- `contracts_specialist` and `merger_agreement_specialist`: their v1 cores are placeholders,
  marked "do not build prompts" until the CUAD- and MAUD-grounded designs (PR #22) replace
  them. The checker refuses a prompt on a placeholder.
- No intent, keywords, subject matter, urgency or any other non-core field is asked for.

## Changes from the sandbox frontrunners, field by field

| Field | Frontrunner rule | Contract rule now in `core_v1` |
| --- | --- | --- |
| insurance `date_of_loss`, inpatient | Admission date | the Claim period start, not the Admission date |
| insurance `policy_number`, property | the header line only | the attachment's number when the header withholds it |
| insurance `claimed_amount`, property | Estimated Damage only | the invoice total including VAT when no Estimated Damage is stated |
| correspondence `sender` | as written (name, title, entity) | the display name in first-last order, no address |
| correspondence `communication_date` | date sent | also: a calendar entry's Date line is the event date, not a send date |
| corporate `entity_name` | the owning company (registrant, issuer, parent) | the entity the record names; null when it never names one |
| corporate `jurisdiction` | for an indenture, its governing-law state | never the governing-law clause, an indenture included |
| corporate `effective_date` | effective, else adoption or filing date | adds the signing or as-of date as the last fallback |

## Not verified

- No model call was made. Whether the prompts hold or raise the per-field scores is unmeasured:
  the sandbox's adoption rule (mean Dojo score not lower by more than 0.02 on the same documents,
  no new parse errors) needs a paired run, which is paid and needs a person's initials. Until
  then the set is a candidate, not a default.
- The sandbox back-fills `intent`, `record_type`, `communication_type` and `claim_type` after
  extraction; no check was made of whether a routing step reads the specialist's own intent,
  which a core prompt no longer asks for.

## Next

1. Sandbox (owner's go-ahead and push access needed): copy the three files as
   `<agent>_core_v1.txt` into `config/prompts/`, add them to the specialist lineage as
   candidates parented on the frontrunners, and name them in the step-2 core run spec. Record
   the source commit and each sha256 from `manifest.yaml`.
2. When G5 lands, re-read each prompt against the approved contract wording and re-pin.
3. When PR #22 replaces the contract and merger cores, add their prompts here.
4. When the engine exists, its prompt-alignment test (`AGENTS.md`, "Adding a prompt set or a
   variant") takes over from the workspace check.
