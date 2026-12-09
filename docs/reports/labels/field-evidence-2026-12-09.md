# Field evidence: mailroom-dataset

**Evidence rules: evidence-rules.yaml version 2026-12-05.2, status provisional.** Every threshold is provisional until the threshold method sets it (docs/plans/2026-12-03-threshold-method-design.md). The rules gate; they do not pick.

- evidence_rules: `{"contracts": {"name": "contracts.yaml", "sha256": "99dc4f36e6d7715526520b92032cac67f8fa849c1053ccb7b2234dc27b4dbb9f"}, "name": "evidence-rules.yaml", "sha256": "c62ca709965f175de1ca45166163ad6188fa8fbb7f1e83bb5b536d20dab2cd79", "source": "docs/plans/2026-12-03-core-extraction-schema-design.md (section 2)", "status": "provisional", "threshold_method": "docs/plans/2026-12-03-threshold-method-design.md", "version": "2026-12-05.2"}`
- label_set: `{"manifest_hash": "be22f72371566d294613ffa0909024a8f62f7e7f679b22c51551706a1a184cae", "name": "current", "snapshots": [{"kind": "review", "manifest_hash": "4e8266d64f0d95259bfe42d4134937bbdb90e510331474657ff7ccdfd8be52f2", "snapshot_id": "gold-review-2026-11-18-r2"}, {"kind": "hub", "manifest_hash": "9b4eec64675844620d223ea5765b80174364366fffc131df9f8d5d2aa188795e", "snapshot_id": "hub-ccd040f6"}, {"kind": "interim", "manifest_hash": "1ddc940d6320eeda66cbbdbf62465e7656cc4488a8e55a92fd0c97048f7457bb", "snapshot_id": "interim-2026-11-01"}, {"kind": "near_gold", "manifest_hash": "e13f04d2bb86b1b924502eb8a04b0a10b1e19a278df738cbc1e424b99dda2e18", "snapshot_id": "near-gold-2026-11-30-r4"}, {"kind": "subclass_correction", "manifest_hash": "842e432b6d1c8305563710ff04b06793f6e804bf55462e2de2f175d65d1ed01e", "snapshot_id": "subclass-corrections-df4dfd1"}]}`
- profile: `{"name": "profile.yaml", "sha256": "bd948c40d179f9b104e7c7c12db51e7e088bc999e5964a9c9ca84e44ce157448"}`
- scoring_fields: `{"canonical_form": "mailroom-labels/scoring-fields/v1", "fields_sha256": "f402d09a71feb3a48f55291bbe4a4c278467652d9bb5f16746c51deb9374ca27", "name": "scoring.yaml"}`
- split: `{"manifest_hash": "4c48481a551f728e1dbe1ad60e401ac1c96a4f3184e73abc342d045dafa80f13", "split_id": "runbook-v2"}`
- subclass_names: `{"name": "subclass-names.yaml", "sha256": "421bf3a4ceda9d7c54a564688c63afd42acda42a6b98d3f800a404c2b4a0a8cc"}`
- counted tiers: gold, ground_truth, silver (every count below rests on these; `by tier` columns show all tiers)
- sets: calibration, dev, heldout, heldout-retired, pool
- pooled counts leave out: heldout, heldout-retired (their documents count only in their own `Valued <set>` columns; `Labelled`, `Valued`, the by-tier columns, the shares and the documents the scaled bars are sized on leave them out)

Counts are documents. `valued` counts non-empty truth; `labelled` adds documented absences. Dominant share: the most common value's share of the labelled documents (empty is one value). Values appear only as tokens.

## contract

Verified documents: 600 (calibration 105, dev 247, heldout 238, heldout-retired 10, pool 0); unverified, not used: 0.

Fields that pass the evidence rules: none.

Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little gold or ground truth; gold gate candidates): agreement_date, contract_value, dispute_forum, parties, signatories.

Class-scope bars, scaled to the class's 352 documents in the pooled sets: valued_min 25, dev_min 10, confirming_min 10.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued heldout-retired | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value | Verdict |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| agreement_date | date | class | 116 | 88 | 22 | 66 | 55 | 4 | 0 | 0/0/88 | 0.241 | 0.319 | (empty) | fail: unconfirmed_by_truth |
| contract_value | money | class | 279 | 69 | 23 | 46 | 22 | 2 | 0 | 0/0/69 | 0.753 | 0.753 | (empty) | fail: unconfirmed_by_truth |
| cuad_clause_labels | free_text | class | 306 | 306 | 96 | 210 | 196 | 7 | 0 | 0/306/0 | 0.003 | 0.082 | string of 1366 chars, sha256:fc481436a2f1 | fail: free_text |
| cuad_clauses | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: free_text, no_truth, too_little_truth, unconfirmed_by_truth |
| cuad_family | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| dispute_forum | name | class | 319 | 185 | 50 | 135 | 20 | 1 | 0 | 0/0/185 | 0.420 | 0.423 | (empty) | fail: unconfirmed_by_truth |
| document_name | name | class | 50 | 49 | 0 | 49 | 0 | 0 | 0 | 0/0/49 | 0.080 | 0.320 | string of 20 chars, sha256:cccd1317555f | fail: too_little_truth, unconfirmed_by_truth |
| effective_date | date | class | 107 | 37 | 1 | 36 | 5 | 0 | 0 | 0/0/37 | 0.654 | 0.682 | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| expiration_date | date | class | 291 | 24 | 8 | 16 | 5 | 1 | 0 | 0/0/24 | 0.918 | 0.918 | (empty) | fail: too_little_truth, unconfirmed_by_truth, near_constant, fixed_by_subclass |
| governing_law | name | class | 37 | 28 | 0 | 28 | 0 | 0 | 0 | 0/0/28 | 0.243 | 0.514 | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| parties | entity_list:name | class | 86 | 86 | 7 | 79 | 11 | 0 | 0 | 0/0/86 | 0.012 | 0.233 | list of 2, sha256:b53db32cc9e1 | fail: unconfirmed_by_truth |
| party_roles | entity_list:free_text | class | 312 | 312 | 92 | 220 | 63 | 4 | 0 | 0/0/312 | 0.006 | 0.093 | list of 4, sha256:32375ac7b954 | fail: free_text, unconfirmed_by_truth |
| payment_terms | free_text | class | 323 | 258 | 73 | 185 | 42 | 3 | 0 | 0/0/258 | 0.201 | 0.214 | (empty) | fail: free_text, unconfirmed_by_truth |
| renewal_terms | free_text | class | 70 | 41 | 0 | 41 | 0 | 0 | 0 | 0/0/41 | 0.414 | 0.571 | (empty) | fail: free_text, too_little_truth, unconfirmed_by_truth |
| signatories | entity_list:name | class | 306 | 224 | 54 | 170 | 57 | 4 | 0 | 0/0/224 | 0.268 | 0.278 | (empty) | fail: unconfirmed_by_truth |
| term_length | free_text | class | 58 | 35 | 0 | 35 | 0 | 0 | 0 | 0/0/35 | 0.397 | 0.517 | (empty) | fail: free_text, too_little_truth, unconfirmed_by_truth |
| termination_notice_period | free_text | class | 261 | 164 | 44 | 120 | 20 | 2 | 0 | 0/0/164 | 0.372 | 0.379 | (empty) | fail: free_text, unconfirmed_by_truth |
| territory | free_text | class | 321 | 128 | 30 | 98 | 6 | 1 | 0 | 0/0/128 | 0.601 | 0.623 | (empty) | fail: free_text, unconfirmed_by_truth |

## corporate_record

Verified documents: 444 (calibration 122, dev 160, heldout 162, heldout-retired 0, pool 0); unverified, not used: 6.

Fields that pass the evidence rules: entity_name.

Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little gold or ground truth; gold gate candidates): attorneys_in_fact, effective_date, instrument_kind, jurisdiction, officer_title, principal, securities_series, signatories, subsidiaries, subsidiary_jurisdictions, trustee.

Class-scope bars, scaled to the class's 282 documents in the pooled sets: valued_min 20, dev_min 10, confirming_min 10.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued heldout-retired | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value | Verdict |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| acting_body | name | subclass (1) | 1 | 1 | 0 | 1 | 2 | 0 | 0 | 0/0/1 | 1.000 | - | string of 18 chars, sha256:9c33a413381b | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| action_approved | free_text | subclass (1) | 1 | 1 | 0 | 1 | 2 | 0 | 0 | 0/0/1 | 1.000 | - | string of 259 chars, sha256:5251f796cd26 | fail: free_text, too_little_truth, unconfirmed_by_truth, near_constant |
| addressee | name | subclass (1) | 39 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | - | (empty) | fail: no_truth, too_little_truth, unconfirmed_by_truth, near_constant |
| amended_provisions | entity_list:free_text | subclass (1) | 66 | 66 | 36 | 30 | 0 | 0 | 0 | 0/0/66 | 0.091 | - | list of 1, sha256:644f9e187406 | fail: free_text, unconfirmed_by_truth |
| approval_date | date | subclass (1) | 66 | 6 | 4 | 2 | 0 | 0 | 0 | 0/0/6 | 0.909 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| attorneys_in_fact | entity_list:name | subclass (1) | 16 | 16 | 7 | 9 | 1 | 0 | 0 | 0/0/16 | 0.125 | - | list of 5, sha256:bbd39336ba88 | fail: unconfirmed_by_truth |
| authority_scope | free_text | subclass (1) | 16 | 16 | 7 | 9 | 1 | 0 | 0 | 0/0/16 | 0.125 | - | string of 362 chars, sha256:bc3e03627fb7 | fail: free_text, unconfirmed_by_truth |
| authorized_capital | free_text | subclass (1) | 42 | 40 | 16 | 24 | 3 | 0 | 0 | 0/0/40 | 0.071 | - | string of 47 chars, sha256:7e57b08ca6c6 | fail: free_text, unconfirmed_by_truth |
| certified_matter | free_text | subclass (1) | 39 | 37 | 20 | 17 | 0 | 0 | 0 | 0/0/37 | 0.051 | - | (empty) | fail: free_text, unconfirmed_by_truth |
| certifying_officer | name | subclass (2) | 59 | 33 | 11 | 22 | 0 | 0 | 0 | 0/0/33 | 0.441 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| effective_date | date | class | 282 | 173 | 73 | 100 | 104 | 0 | 0 | 2/0/171 | 0.387 | 0.390 | (empty) | fail: unconfirmed_by_truth |
| entity_name | name | class | 282 | 279 | 121 | 158 | 162 | 0 | 0 | 0/260/19 | 0.032 | 0.117 | string of 18 chars, sha256:08ddbd1c427d | pass |
| exercise_price | money | subclass (1) | 27 | 7 | 4 | 3 | 0 | 0 | 0 | 0/0/7 | 0.741 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| expiration_date | date | subclass (1) | 16 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | - | (empty) | fail: no_truth, too_little_truth, unconfirmed_by_truth, near_constant |
| filing_number | id | class | 184 | 23 | 10 | 13 | 5 | 0 | 0 | 0/0/23 | 0.875 | 0.875 | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| guarantors | entity_list:name | subclass (1) | 37 | 10 | 3 | 7 | 0 | 0 | 0 | 0/0/10 | 0.730 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| holder | name | subclass (1) | 27 | 14 | 5 | 9 | 1 | 0 | 0 | 0/0/14 | 0.481 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| incorporators | entity_list:name | subclass (1) | 43 | 17 | 8 | 9 | 0 | 0 | 0 | 0/0/17 | 0.605 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| instrument_kind | name | subclass (1) | 27 | 26 | 9 | 17 | 1 | 0 | 0 | 0/0/26 | 0.370 | - | string of 19 chars, sha256:e00c91f29e2b | fail: unconfirmed_by_truth |
| intent | label | class | 282 | 282 | 122 | 160 | 162 | 0 | 0 | 0/282/0 | 0.330 | 0.929 | string of 16 chars, sha256:5e97333bb931 | fail: descriptive, fixed_by_subclass |
| jurisdiction | name | class | 257 | 228 | 102 | 126 | 128 | 0 | 0 | 0/0/228 | 0.564 | 0.658 | string of 8 chars, sha256:4f77490bc70d | fail: unconfirmed_by_truth |
| keywords | entity_list:name | class | 282 | 282 | 122 | 160 | 162 | 0 | 0 | 0/282/0 | 0.025 | 0.103 | list of 2, sha256:a42c78af873e | fail: descriptive |
| last_amended_date | date | subclass (1) | 20 | 12 | 1 | 11 | 0 | 0 | 0 | 0/0/12 | 0.400 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| maturity_date | date | subclass (1) | 36 | 4 | 2 | 2 | 0 | 0 | 0 | 0/0/4 | 0.889 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| officer_title | name | subclass (1) | 39 | 24 | 12 | 12 | 0 | 0 | 0 | 0/0/24 | 0.385 | - | (empty) | fail: unconfirmed_by_truth |
| organizers | entity_list:name | subclass (1) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| principal | name | subclass (1) | 16 | 16 | 7 | 9 | 0 | 0 | 0 | 0/0/16 | 0.125 | - | string of 18 chars, sha256:503933a2040f | fail: unconfirmed_by_truth |
| principal_amount | money | subclass (1) | 32 | 11 | 4 | 7 | 0 | 0 | 0 | 0/0/11 | 0.656 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| prior_entity_name | name | subclass (1) | 66 | 7 | 1 | 6 | 0 | 0 | 0 | 0/0/7 | 0.894 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| record_type | name | class | 282 | 282 | 122 | 160 | 162 | 0 | 0 | 0/282/0 | 0.457 | 0.929 | string of 5 chars, sha256:d448c0e0f65d | fail: fixed_by_subclass |
| registered_agent | name | subclass (2) | 43 | 34 | 15 | 19 | 2 | 0 | 0 | 0/0/34 | 0.209 | - | (empty) | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| resolutions | entity_list:free_text | subclass (1) | 1 | 1 | 0 | 1 | 2 | 0 | 0 | 0/0/1 | 1.000 | - | list of 1, sha256:77e53c846ba7 | fail: free_text, too_little_truth, unconfirmed_by_truth, near_constant |
| rights_agent | name | subclass (1) | 27 | 1 | 0 | 1 | 0 | 0 | 0 | 0/0/1 | 0.963 | - | (empty) | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| securities_covered | free_text | subclass (1) | 27 | 26 | 8 | 18 | 0 | 0 | 0 | 0/0/26 | 0.074 | - | string of 75 chars, sha256:ea9d8ab32f60 | fail: free_text, unconfirmed_by_truth |
| securities_series | name | subclass (1) | 36 | 28 | 12 | 16 | 1 | 0 | 0 | 0/0/28 | 0.222 | - | (empty) | fail: unconfirmed_by_truth |
| signatories | entity_list:name | class | 265 | 176 | 78 | 98 | 107 | 0 | 0 | 1/0/175 | 0.336 | 0.347 | (empty) | fail: unconfirmed_by_truth |
| subject_matter | free_text | class | 282 | 282 | 122 | 160 | 162 | 0 | 0 | 0/282/0 | 0.025 | 0.103 | string of 46 chars, sha256:a3b640104ae1 | fail: free_text, descriptive |
| subsidiaries | entity_list:name | subclass (1) | 33 | 33 | 13 | 20 | 8 | 0 | 0 | 0/0/33 | 0.030 | - | list of 5, sha256:d2c9333a5446 | fail: unconfirmed_by_truth |
| subsidiary_jurisdictions | entity_list:name | subclass (1) | 33 | 31 | 12 | 19 | 8 | 0 | 0 | 0/0/31 | 0.121 | - | list of 1, sha256:271f7b4600a0 | fail: unconfirmed_by_truth |
| trustee | name | subclass (1) | 37 | 37 | 17 | 20 | 1 | 0 | 0 | 0/0/37 | 0.243 | - | string of 30 chars, sha256:d3db8c16a6b3 | fail: unconfirmed_by_truth |

### corporate_record: subclass-scoped fields

| Field | Subclass | Documents | Pooled documents | Labelled | Valued | Valued per set | Valued by tier (gold/gt/silver) | Dominant share | Verdict |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: | --- |
| acting_body | board_resolution | 2 | 1 | 1 | 1 | calibration 0, dev 1, heldout 0, heldout-retired 0, pool 0 | 0/0/1 | 1.000 | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| action_approved | board_resolution | 2 | 1 | 1 | 1 | calibration 0, dev 1, heldout 0, heldout-retired 0, pool 0 | 0/0/1 | 1.000 | fail: free_text, too_little_truth, unconfirmed_by_truth, near_constant |
| addressee | officer_certificate | 55 | 39 | 39 | 0 | calibration 0, dev 0, heldout 0, heldout-retired 0, pool 0 | 0/0/0 | 1.000 | fail: no_truth, too_little_truth, unconfirmed_by_truth, near_constant |
| amended_provisions | charter_amendment | 89 | 66 | 66 | 66 | calibration 36, dev 30, heldout 0, heldout-retired 0, pool 0 | 0/0/66 | 0.091 | fail: free_text, unconfirmed_by_truth |
| approval_date | charter_amendment | 89 | 66 | 66 | 6 | calibration 4, dev 2, heldout 0, heldout-retired 0, pool 0 | 0/0/6 | 0.909 | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| attorneys_in_fact | powers_of_attorney | 26 | 16 | 16 | 16 | calibration 7, dev 9, heldout 1, heldout-retired 0, pool 0 | 0/0/16 | 0.125 | fail: unconfirmed_by_truth |
| authority_scope | powers_of_attorney | 26 | 16 | 16 | 16 | calibration 7, dev 9, heldout 1, heldout-retired 0, pool 0 | 0/0/16 | 0.125 | fail: free_text, unconfirmed_by_truth |
| authorized_capital | articles_of_incorporation | 72 | 43 | 42 | 40 | calibration 16, dev 24, heldout 3, heldout-retired 0, pool 0 | 0/0/40 | 0.071 | fail: free_text, unconfirmed_by_truth |
| certified_matter | officer_certificate | 55 | 39 | 39 | 37 | calibration 20, dev 17, heldout 0, heldout-retired 0, pool 0 | 0/0/37 | 0.051 | fail: free_text, unconfirmed_by_truth |
| certifying_officer | bylaws | 42 | 20 | 20 | 10 | calibration 0, dev 10, heldout 0, heldout-retired 0, pool 0 | 0/0/10 | 0.500 | fail: too_little_truth, unconfirmed_by_truth |
| certifying_officer | officer_certificate | 55 | 39 | 39 | 23 | calibration 11, dev 12, heldout 0, heldout-retired 0, pool 0 | 0/0/23 | 0.410 | fail: too_little_truth, unconfirmed_by_truth |
| exercise_price | rights_instrument | 48 | 27 | 27 | 7 | calibration 4, dev 3, heldout 0, heldout-retired 0, pool 0 | 0/0/7 | 0.741 | fail: too_little_truth, unconfirmed_by_truth |
| expiration_date | powers_of_attorney | 26 | 16 | 16 | 0 | calibration 0, dev 0, heldout 0, heldout-retired 0, pool 0 | 0/0/0 | 1.000 | fail: no_truth, too_little_truth, unconfirmed_by_truth, near_constant |
| guarantors | indenture | 57 | 37 | 37 | 10 | calibration 3, dev 7, heldout 0, heldout-retired 0, pool 0 | 0/0/10 | 0.730 | fail: too_little_truth, unconfirmed_by_truth |
| holder | rights_instrument | 48 | 27 | 27 | 14 | calibration 5, dev 9, heldout 1, heldout-retired 0, pool 0 | 0/0/14 | 0.481 | fail: too_little_truth, unconfirmed_by_truth |
| incorporators | articles_of_incorporation | 72 | 43 | 43 | 17 | calibration 8, dev 9, heldout 0, heldout-retired 0, pool 0 | 0/0/17 | 0.605 | fail: too_little_truth, unconfirmed_by_truth |
| instrument_kind | rights_instrument | 48 | 27 | 27 | 26 | calibration 9, dev 17, heldout 1, heldout-retired 0, pool 0 | 0/0/26 | 0.370 | fail: unconfirmed_by_truth |
| last_amended_date | bylaws | 42 | 20 | 20 | 12 | calibration 1, dev 11, heldout 0, heldout-retired 0, pool 0 | 0/0/12 | 0.400 | fail: too_little_truth, unconfirmed_by_truth |
| maturity_date | indenture | 57 | 37 | 36 | 4 | calibration 2, dev 2, heldout 0, heldout-retired 0, pool 0 | 0/0/4 | 0.889 | fail: too_little_truth, unconfirmed_by_truth |
| officer_title | officer_certificate | 55 | 39 | 39 | 24 | calibration 12, dev 12, heldout 0, heldout-retired 0, pool 0 | 0/0/24 | 0.385 | fail: unconfirmed_by_truth |
| organizers | certificate_of_formation | 0 | 0 | 0 | 0 | calibration 0, dev 0, heldout 0, heldout-retired 0, pool 0 | 0/0/0 | - | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| principal | powers_of_attorney | 26 | 16 | 16 | 16 | calibration 7, dev 9, heldout 0, heldout-retired 0, pool 0 | 0/0/16 | 0.125 | fail: unconfirmed_by_truth |
| principal_amount | indenture | 57 | 37 | 32 | 11 | calibration 4, dev 7, heldout 0, heldout-retired 0, pool 0 | 0/0/11 | 0.656 | fail: too_little_truth, unconfirmed_by_truth |
| prior_entity_name | charter_amendment | 89 | 66 | 66 | 7 | calibration 1, dev 6, heldout 0, heldout-retired 0, pool 0 | 0/0/7 | 0.894 | fail: too_little_truth, unconfirmed_by_truth |
| registered_agent | articles_of_incorporation | 72 | 43 | 43 | 34 | calibration 15, dev 19, heldout 2, heldout-retired 0, pool 0 | 0/0/34 | 0.209 | fail: unconfirmed_by_truth |
| registered_agent | certificate_of_formation | 0 | 0 | 0 | 0 | calibration 0, dev 0, heldout 0, heldout-retired 0, pool 0 | 0/0/0 | - | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| resolutions | board_resolution | 2 | 1 | 1 | 1 | calibration 0, dev 1, heldout 0, heldout-retired 0, pool 0 | 0/0/1 | 1.000 | fail: free_text, too_little_truth, unconfirmed_by_truth, near_constant |
| rights_agent | rights_instrument | 48 | 27 | 27 | 1 | calibration 0, dev 1, heldout 0, heldout-retired 0, pool 0 | 0/0/1 | 0.963 | fail: too_little_truth, unconfirmed_by_truth, near_constant |
| securities_covered | rights_instrument | 48 | 27 | 27 | 26 | calibration 8, dev 18, heldout 0, heldout-retired 0, pool 0 | 0/0/26 | 0.074 | fail: free_text, unconfirmed_by_truth |
| securities_series | indenture | 57 | 37 | 36 | 28 | calibration 12, dev 16, heldout 1, heldout-retired 0, pool 0 | 0/0/28 | 0.222 | fail: unconfirmed_by_truth |
| subsidiaries | subsidiary_list | 53 | 33 | 33 | 33 | calibration 13, dev 20, heldout 8, heldout-retired 0, pool 0 | 0/0/33 | 0.030 | fail: unconfirmed_by_truth |
| subsidiary_jurisdictions | subsidiary_list | 53 | 33 | 33 | 31 | calibration 12, dev 19, heldout 8, heldout-retired 0, pool 0 | 0/0/31 | 0.121 | fail: unconfirmed_by_truth |
| trustee | indenture | 57 | 37 | 37 | 37 | calibration 17, dev 20, heldout 1, heldout-retired 0, pool 0 | 0/0/37 | 0.243 | fail: unconfirmed_by_truth |

## correspondence

Verified documents: 1000 (calibration 356, dev 201, heldout 249, heldout-retired 0, pool 194); unverified, not used: 0.

Fields that pass the evidence rules: none.

Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little gold or ground truth; gold gate candidates): communication_date, recipient, sender, urgency.

Class-scope bars, scaled to the class's 751 documents in the pooled sets: valued_min 30, dev_min 10, confirming_min 16.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued heldout-retired | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value | Verdict |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| action_items | entity_list | class | 751 | 298 | 143 | 77 | 112 | 0 | 78 | 0/0/298 | 0.603 | 0.603 | (empty) | fail: free_text, unconfirmed_by_truth |
| additional_recipients | entity_list | class | 751 | 277 | 132 | 78 | 100 | 0 | 67 | 0/0/277 | 0.631 | 0.631 | (empty) | fail: free_text, unconfirmed_by_truth |
| communication_date | date | class | 751 | 459 | 222 | 116 | 169 | 0 | 121 | 0/0/459 | 0.389 | 0.389 | (empty) | fail: unconfirmed_by_truth |
| communication_type | label | class | 232 | 232 | 95 | 89 | 68 | 0 | 48 | 0/0/232 | 0.168 | 1.000 | string of 5 chars, sha256:d55b99efba68 | fail: unconfirmed_by_truth, fixed_by_subclass |
| content_topic | label | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/751/0 | 0.558 | 0.578 | string of 16 chars, sha256:753e93c7763e | fail: free_text |
| demand_amount | money | class | 751 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | 1.000 | (empty) | fail: no_truth, too_little_truth, unconfirmed_by_truth, near_constant, fixed_by_subclass |
| intent | label | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/751/0 | 0.222 | 0.368 | string of 7 chars, sha256:8869ad22943e | fail: descriptive |
| keywords | entity_list:name | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/751/0 | 0.005 | 0.016 | list of 5, sha256:77b9376af296 | fail: descriptive |
| recipient | name | class | 751 | 555 | 253 | 147 | 189 | 0 | 155 | 0/0/555 | 0.261 | 0.265 | (empty) | fail: unconfirmed_by_truth |
| sender | name | class | 751 | 649 | 309 | 171 | 223 | 0 | 169 | 0/0/649 | 0.136 | 0.140 | (empty) | fail: unconfirmed_by_truth |
| sentiment_label | label | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/751/0 | 0.578 | 0.595 | string of 7 chars, sha256:9d3b02424c51 | fail: free_text |
| subject_matter | free_text | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/751/0 | 0.137 | 0.153 | string of 43 chars, sha256:381c0a049338 | fail: free_text, descriptive |
| urgency | label | class | 751 | 751 | 356 | 201 | 249 | 0 | 194 | 0/0/751 | 0.884 | 0.884 | string of 7 chars, sha256:82f552a6a429 | fail: unconfirmed_by_truth |

## insurance_claim

Verified documents: 1100 (calibration 383, dev 229, heldout 280, heldout-retired 0, pool 208); unverified, not used: 0.

Fields that pass the evidence rules: adjuster, claim_number, claimed_amount, date_filed, date_of_loss, insured_party, insurer, policy_number.

Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little gold or ground truth; gold gate candidates): none.

Class-scope bars, scaled to the class's 820 documents in the pooled sets: valued_min 30, dev_min 10, confirming_min 17.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued heldout-retired | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value | Verdict |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| adjuster | name | class | 820 | 112 | 53 | 31 | 38 | 0 | 28 | 0/112/0 | 0.863 | 0.863 | (empty) | pass |
| claim_checklist | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: free_text, no_truth, too_little_truth, unconfirmed_by_truth |
| claim_number | id | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.001 | 0.007 | string of 15 chars, sha256:3ca68b1d7630 | pass |
| claim_type | label | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.545 | 1.000 | string of 6 chars, sha256:69b7c75b4a02 | fail: fixed_by_subclass |
| claimed_amount | money | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.071 | 0.154 | string of 4 chars, sha256:95d90d488a0d | pass |
| cms_source_table | label | class | 445 | 445 | 208 | 123 | 91 | 0 | 114 | 0/0/445 | 0.258 | 1.000 | string of 10 chars, sha256:9ae73c8fd297 | fail: free_text, unconfirmed_by_truth, fixed_by_subclass |
| coverage_determination | label | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.604 | 0.907 | string of 8 chars, sha256:70ab47ec8fbd | fail: fixed_by_subclass |
| damages_description | free_text | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.044 | 0.056 | string of 68 chars, sha256:7dfdce8528f2 | fail: free_text |
| date_filed | date | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.006 | 0.022 | string of 10 chars, sha256:b838994af347 | pass |
| date_of_loss | date | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.006 | 0.022 | string of 10 chars, sha256:57f559295801 | pass |
| denial_reasons | entity_list:free_text | class | 820 | 28 | 13 | 9 | 8 | 0 | 6 | 0/28/0 | 0.966 | 0.966 | (empty) | fail: free_text, too_little_truth, near_constant, fixed_by_subclass |
| insured_party | name | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.005 | 0.018 | string of 14 chars, sha256:0bde3e359568 | pass |
| insurer | name | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.545 | 0.790 | string of 12 chars, sha256:315537518d64 | pass |
| intent | label | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.545 | 0.863 | string of 17 chars, sha256:eea66e1e5138 | fail: descriptive |
| keywords | entity_list:name | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.001 | 0.007 | list of 7, sha256:444cd691c1f1 | fail: descriptive |
| policy_number | id | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.002 | 0.007 | string of 16 chars, sha256:0f7ad42b2371 | pass |
| subject_matter | free_text | class | 820 | 820 | 383 | 229 | 280 | 0 | 208 | 0/820/0 | 0.002 | 0.009 | string of 63 chars, sha256:88747e5b224d | fail: free_text, descriptive |
| supporting_documents | entity_list | class | 820 | 816 | 381 | 229 | 278 | 0 | 206 | 0/816/0 | 0.177 | 0.344 | list of 1, sha256:551182defaef | fail: free_text |

## merger_agreement

Verified documents: 152 (calibration 34, dev 59, heldout 59, heldout-retired 0, pool 0); unverified, not used: 0.

Fields that pass the evidence rules: none.

Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little gold or ground truth; gold gate candidates): acquirer, agreement_date, document_name, financial_advisors, governing_law, legal_counsel, merger_sub, outside_date, parties, per_share_cash_amount, signatories, target, target_termination_fee.

Class-scope bars, scaled to the class's 93 documents in the pooled sets: valued_min 10, dev_min 5, confirming_min 10.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued heldout-retired | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value | Verdict |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| acquirer | name | class | 27 | 27 | 1 | 26 | 2 | 0 | 0 | 0/0/27 | 0.037 | 0.148 | string of 16 chars, sha256:b2952fda73b1 | fail: unconfirmed_by_truth |
| agreement_date | date | class | 43 | 43 | 0 | 43 | 0 | 0 | 0 | 0/0/43 | 0.047 | 0.116 | string of 10 chars, sha256:f4bec44e4df9 | fail: unconfirmed_by_truth |
| document_name | name | class | 42 | 42 | 4 | 38 | 9 | 0 | 0 | 0/0/42 | 0.857 | 0.857 | string of 28 chars, sha256:4c6322abd824 | fail: unconfirmed_by_truth |
| effective_date | date | class | 61 | 15 | 3 | 12 | 8 | 0 | 0 | 0/0/15 | 0.754 | 0.754 | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| effective_time | free_text | class | 58 | 57 | 1 | 56 | 0 | 0 | 0 | 0/0/57 | 0.034 | 0.086 | string of 365 chars, sha256:cd637c76be72 | fail: free_text, unconfirmed_by_truth |
| exchange_ratio | free_text | class | 45 | 16 | 0 | 16 | 2 | 0 | 0 | 0/0/16 | 0.644 | 0.689 | (empty) | fail: free_text, too_little_truth, unconfirmed_by_truth |
| financial_advisors | entity_list:name | class | 55 | 55 | 0 | 55 | 1 | 0 | 0 | 0/0/55 | 0.036 | 0.091 | list of 3, sha256:6082b60ad36e | fail: unconfirmed_by_truth |
| governing_law | name | class | 41 | 41 | 4 | 37 | 9 | 0 | 0 | 0/0/41 | 0.805 | 0.805 | string of 17 chars, sha256:d921ec48259c | fail: unconfirmed_by_truth |
| intent | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: descriptive, no_truth, too_little_truth, unconfirmed_by_truth |
| keywords | entity_list:name | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: descriptive, no_truth, too_little_truth, unconfirmed_by_truth |
| legal_counsel | entity_list:name | class | 30 | 30 | 0 | 30 | 1 | 0 | 0 | 0/0/30 | 0.100 | 0.167 | list of 2, sha256:ac121edc4548 | fail: unconfirmed_by_truth |
| maud_clause_labels | free_text | class | 93 | 93 | 34 | 59 | 59 | 0 | 0 | 0/93/0 | 0.011 | 0.043 | string of 6379 chars, sha256:3aa87288dda9 | fail: free_text |
| maud_clauses | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: free_text, no_truth, too_little_truth, unconfirmed_by_truth |
| merger_consideration | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: no_truth, too_little_truth, unconfirmed_by_truth |
| merger_sub | entity_list:name | class | 53 | 45 | 1 | 44 | 0 | 0 | 0 | 0/0/45 | 0.151 | 0.170 | (empty) | fail: unconfirmed_by_truth |
| outside_date | date | class | 31 | 31 | 0 | 31 | 0 | 0 | 0 | 0/0/31 | 0.065 | 0.161 | string of 10 chars, sha256:5ce8fdc631b0 | fail: unconfirmed_by_truth |
| parent_termination_fee | money | class | 43 | 17 | 0 | 17 | 0 | 0 | 0 | 0/0/17 | 0.605 | 0.605 | (empty) | fail: too_little_truth, unconfirmed_by_truth |
| parties | entity_list:name | class | 50 | 50 | 0 | 50 | 0 | 0 | 0 | 0/0/50 | 0.020 | 0.080 | list of 3, sha256:68a4ae4a67d7 | fail: unconfirmed_by_truth |
| per_share_cash_amount | money | class | 48 | 30 | 1 | 29 | 1 | 0 | 0 | 0/0/30 | 0.375 | 0.438 | (empty) | fail: unconfirmed_by_truth |
| signatories | entity_list:name | class | 56 | 56 | 0 | 56 | 1 | 0 | 0 | 0/0/56 | 0.036 | 0.089 | list of 2, sha256:35f7d5ca5eb8 | fail: unconfirmed_by_truth |
| subject_matter | free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - | fail: free_text, descriptive, no_truth, too_little_truth, unconfirmed_by_truth |
| target | name | class | 22 | 22 | 1 | 21 | 2 | 0 | 0 | 0/0/22 | 0.045 | 0.182 | string of 39 chars, sha256:0998df26df32 | fail: unconfirmed_by_truth |
| target_termination_fee | money | class | 43 | 43 | 0 | 43 | 1 | 0 | 0 | 0/0/43 | 0.047 | 0.116 | string of 12 chars, sha256:bf91ee646916 | fail: unconfirmed_by_truth |
