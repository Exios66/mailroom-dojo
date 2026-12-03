# Field evidence: mailroom-dataset

- label_set: `{"manifest_hash": "9ee14bad84af5fadf9c9bb97b523311838bced25cd29ef10c75946cc5af70355", "name": "current", "snapshots": [{"kind": "review", "manifest_hash": "4e8266d64f0d95259bfe42d4134937bbdb90e510331474657ff7ccdfd8be52f2", "snapshot_id": "gold-review-2026-11-18-r2"}, {"kind": "hub", "manifest_hash": "9b4eec64675844620d223ea5765b80174364366fffc131df9f8d5d2aa188795e", "snapshot_id": "hub-ccd040f6"}, {"kind": "interim", "manifest_hash": "1ddc940d6320eeda66cbbdbf62465e7656cc4488a8e55a92fd0c97048f7457bb", "snapshot_id": "interim-2026-11-01"}, {"kind": "near_gold", "manifest_hash": "731c6d53aac7b0168d75a9ed15de005fd743d482eaf25511881b08d92a69a22b", "snapshot_id": "near-gold-2026-11-30"}]}`
- profile: `{"name": "profile.yaml", "sha256": "5d1f895089c6c436f46126deb8d512b4ec47b4a0ee848598478b0a7b6689bd51"}`
- scoring_profile: `{"name": "scoring.yaml", "sha256": "9d5900e1fdbe1cf8b8941e795e1541c3a0719b600dc96a14c765b50a4ecc939a"}`
- split: `{"manifest_hash": "5c3674b32891f8c235f4884bc251b6bcb5f0e20d725c0ebfca8001331f97d56a", "split_id": "runbook-v2"}`
- counted tiers: gold, ground_truth, silver (every count below rests on these; `by tier` columns show all tiers)
- sets: calibration, dev, heldout, pool

Counts are documents. `valued` counts non-empty truth; `labelled` adds documented absences. Dominant share: the most common value's share of the labelled documents (empty is one value). Values appear only as tokens.

## contract

Verified documents: 600 (calibration 105, dev 247, heldout 248, pool 0); unverified, not used: 0.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| agreement_date | date | class | 185 | 147 | 22 | 66 | 59 | 0 | 0/0/147 | 0.205 | 0.270 | (empty) |
| contract_value | money | class | 351 | 93 | 23 | 46 | 24 | 0 | 0/0/93 | 0.735 | 0.735 | (empty) |
| cuad_clause_labels | free_text | class | 509 | 509 | 96 | 210 | 203 | 0 | 0/509/0 | 0.002 | 0.051 | string of 1320 chars, sha256:185fb6f9e9b1 |
| cuad_clauses | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| cuad_family | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| dispute_forum | name | class | 391 | 206 | 50 | 135 | 21 | 0 | 0/0/206 | 0.473 | 0.473 | (empty) |
| document_name | name | class | 50 | 49 | 0 | 49 | 0 | 0 | 0/0/49 | 0.080 | 0.340 | string of 20 chars, sha256:cccd1317555f |
| effective_date | date | class | 112 | 42 | 1 | 36 | 5 | 0 | 0/0/42 | 0.625 | 0.670 | (empty) |
| expiration_date | date | class | 363 | 30 | 8 | 16 | 6 | 0 | 0/0/30 | 0.917 | 0.917 | (empty) |
| governing_law | name | class | 37 | 28 | 0 | 28 | 0 | 0 | 0/0/28 | 0.243 | 0.541 | (empty) |
| parties | entity_list:name | class | 97 | 97 | 7 | 79 | 11 | 0 | 0/0/97 | 0.010 | 0.247 | list of 2, sha256:b53db32cc9e1 |
| party_roles | entity_list:free_text | class | 380 | 379 | 92 | 220 | 67 | 0 | 0/0/379 | 0.008 | 0.087 | list of 2, sha256:fd10bfe41474 |
| payment_terms | free_text | class | 395 | 303 | 73 | 185 | 45 | 0 | 0/0/303 | 0.233 | 0.243 | (empty) |
| renewal_terms | free_text | class | 70 | 41 | 0 | 41 | 0 | 0 | 0/0/41 | 0.414 | 0.571 | (empty) |
| signatories | entity_list:name | class | 378 | 285 | 54 | 170 | 61 | 0 | 0/0/285 | 0.246 | 0.257 | (empty) |
| term_length | free_text | class | 58 | 35 | 0 | 35 | 0 | 0 | 0/0/35 | 0.397 | 0.534 | (empty) |
| termination_notice_period | free_text | class | 333 | 186 | 44 | 120 | 22 | 0 | 0/0/186 | 0.441 | 0.444 | (empty) |
| territory | free_text | class | 393 | 135 | 30 | 98 | 7 | 0 | 0/0/135 | 0.656 | 0.664 | (empty) |

## corporate_record

Verified documents: 415 (calibration 113, dev 140, heldout 162, pool 0); unverified, not used: 35.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| acting_body | name | subclass (1) | 3 | 3 | 0 | 1 | 2 | 0 | 0/0/3 | 1.000 | - | string of 18 chars, sha256:9c33a413381b |
| action_approved | free_text | subclass (1) | 3 | 3 | 0 | 1 | 2 | 0 | 0/0/3 | 0.333 | - | string of 259 chars, sha256:2ce12d8572e0 |
| addressee | name | subclass (1) | 39 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | - | (empty) |
| amended_provisions | entity_list:free_text | subclass (1) | 52 | 52 | 35 | 17 | 0 | 0 | 0/0/52 | 0.038 | - | list of 1, sha256:bf1fa06ba8aa |
| approval_date | date | subclass (1) | 52 | 3 | 3 | 0 | 0 | 0 | 0/0/3 | 0.942 | - | (empty) |
| attorneys_in_fact | entity_list:name | subclass (1) | 17 | 17 | 7 | 9 | 1 | 0 | 0/0/17 | 0.118 | - | list of 5, sha256:bbd39336ba88 |
| authority_scope | free_text | subclass (1) | 17 | 17 | 7 | 9 | 1 | 0 | 0/0/17 | 0.118 | - | string of 362 chars, sha256:bc3e03627fb7 |
| authorized_capital | free_text | subclass (1) | 33 | 31 | 9 | 19 | 3 | 0 | 0/0/31 | 0.091 | - | string of 47 chars, sha256:7e57b08ca6c6 |
| certified_matter | free_text | subclass (1) | 39 | 37 | 20 | 17 | 0 | 0 | 0/0/37 | 0.051 | - | (empty) |
| certifying_officer | name | subclass (2) | 56 | 31 | 11 | 20 | 0 | 0 | 0/0/31 | 0.446 | - | (empty) |
| effective_date | date | class | 412 | 250 | 65 | 81 | 104 | 0 | 2/0/248 | 0.393 | 0.398 | (empty) |
| entity_name | name | class | 415 | 412 | 112 | 138 | 162 | 0 | 0/383/29 | 0.034 | 0.092 | string of 18 chars, sha256:08ddbd1c427d |
| exercise_price | money | subclass (1) | 27 | 7 | 4 | 3 | 0 | 0 | 0/0/7 | 0.741 | - | (empty) |
| expiration_date | date | subclass (1) | 16 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | - | (empty) |
| filing_number | id | class | 216 | 22 | 8 | 9 | 5 | 0 | 0/0/22 | 0.898 | 0.898 | (empty) |
| guarantors | entity_list:name | subclass (1) | 37 | 10 | 3 | 7 | 0 | 0 | 0/0/10 | 0.730 | - | (empty) |
| holder | name | subclass (1) | 28 | 15 | 5 | 9 | 1 | 0 | 0/0/15 | 0.464 | - | (empty) |
| incorporators | entity_list:name | subclass (1) | 33 | 8 | 3 | 5 | 0 | 0 | 0/0/8 | 0.758 | - | (empty) |
| instrument_kind | name | subclass (1) | 28 | 27 | 9 | 17 | 1 | 0 | 0/0/27 | 0.357 | - | string of 19 chars, sha256:e00c91f29e2b |
| intent | label | class | 415 | 415 | 113 | 140 | 162 | 0 | 0/415/0 | 0.296 | 1.000 | string of 16 chars, sha256:5e97333bb931 |
| jurisdiction | name | class | 369 | 329 | 93 | 108 | 128 | 0 | 0/0/329 | 0.561 | 0.637 | string of 8 chars, sha256:4f77490bc70d |
| keywords | entity_list:name | class | 415 | 415 | 113 | 140 | 162 | 0 | 0/415/0 | 0.022 | 0.077 | list of 2, sha256:a42c78af873e |
| last_amended_date | date | subclass (1) | 17 | 9 | 0 | 9 | 0 | 0 | 0/0/9 | 0.471 | - | (empty) |
| maturity_date | date | subclass (1) | 36 | 4 | 2 | 2 | 0 | 0 | 0/0/4 | 0.889 | - | (empty) |
| officer_title | name | subclass (1) | 39 | 24 | 12 | 12 | 0 | 0 | 0/0/24 | 0.385 | - | (empty) |
| organizers | entity_list:name | subclass (1) | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| principal | name | subclass (1) | 16 | 16 | 7 | 9 | 0 | 0 | 0/0/16 | 0.125 | - | string of 18 chars, sha256:503933a2040f |
| principal_amount | money | subclass (1) | 32 | 11 | 4 | 7 | 0 | 0 | 0/0/11 | 0.656 | - | (empty) |
| prior_entity_name | name | subclass (1) | 52 | 2 | 1 | 1 | 0 | 0 | 0/0/2 | 0.962 | - | (empty) |
| record_type | name | class | 415 | 415 | 113 | 140 | 162 | 0 | 0/415/0 | 0.448 | 1.000 | string of 5 chars, sha256:d448c0e0f65d |
| registered_agent | name | subclass (2) | 34 | 24 | 8 | 14 | 2 | 0 | 0/0/24 | 0.294 | - | (empty) |
| resolutions | entity_list:free_text | subclass (1) | 3 | 3 | 0 | 1 | 2 | 0 | 0/0/3 | 0.333 | - | list of 1, sha256:59a43c85be59 |
| rights_agent | name | subclass (1) | 27 | 1 | 0 | 1 | 0 | 0 | 0/0/1 | 0.963 | - | (empty) |
| securities_covered | free_text | subclass (1) | 27 | 26 | 8 | 18 | 0 | 0 | 0/0/26 | 0.074 | - | string of 75 chars, sha256:ea9d8ab32f60 |
| securities_series | name | subclass (1) | 37 | 29 | 12 | 16 | 1 | 0 | 0/0/29 | 0.216 | - | (empty) |
| signatories | entity_list:name | class | 377 | 255 | 70 | 78 | 107 | 0 | 5/0/250 | 0.324 | 0.332 | (empty) |
| subject_matter | free_text | class | 415 | 415 | 113 | 140 | 162 | 0 | 0/415/0 | 0.022 | 0.077 | string of 46 chars, sha256:a3b640104ae1 |
| subsidiaries | entity_list:name | subclass (1) | 41 | 41 | 13 | 20 | 8 | 0 | 0/0/41 | 0.024 | - | list of 5, sha256:d2c9333a5446 |
| subsidiary_jurisdictions | entity_list:name | subclass (1) | 41 | 39 | 12 | 19 | 8 | 0 | 0/0/39 | 0.122 | - | list of 1, sha256:271f7b4600a0 |
| trustee | name | subclass (1) | 38 | 38 | 17 | 20 | 1 | 0 | 0/0/38 | 0.237 | - | string of 30 chars, sha256:d3db8c16a6b3 |

### corporate_record: subclass-scoped fields

| Field | Subclass | Documents | Labelled | Valued | Valued per set | Dominant share |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| acting_body | board_resolution | 17 | 3 | 3 | calibration 0, dev 1, heldout 2, pool 0 | 1.000 |
| action_approved | board_resolution | 17 | 3 | 3 | calibration 0, dev 1, heldout 2, pool 0 | 0.333 |
| addressee | officer_certificate | 59 | 39 | 0 | calibration 0, dev 0, heldout 0, pool 0 | 1.000 |
| amended_provisions | charter_amendment | 72 | 52 | 52 | calibration 35, dev 17, heldout 0, pool 0 | 0.038 |
| approval_date | charter_amendment | 72 | 52 | 3 | calibration 3, dev 0, heldout 0, pool 0 | 0.942 |
| attorneys_in_fact | powers_of_attorney | 26 | 17 | 17 | calibration 7, dev 9, heldout 1, pool 0 | 0.118 |
| authority_scope | powers_of_attorney | 26 | 17 | 17 | calibration 7, dev 9, heldout 1, pool 0 | 0.118 |
| authorized_capital | articles_of_incorporation | 51 | 33 | 31 | calibration 9, dev 19, heldout 3, pool 0 | 0.091 |
| certified_matter | officer_certificate | 59 | 39 | 37 | calibration 20, dev 17, heldout 0, pool 0 | 0.051 |
| certifying_officer | bylaws | 33 | 17 | 8 | calibration 0, dev 8, heldout 0, pool 0 | 0.529 |
| certifying_officer | officer_certificate | 59 | 39 | 23 | calibration 11, dev 12, heldout 0, pool 0 | 0.410 |
| exercise_price | rights_instrument | 47 | 27 | 7 | calibration 4, dev 3, heldout 0, pool 0 | 0.741 |
| expiration_date | powers_of_attorney | 26 | 16 | 0 | calibration 0, dev 0, heldout 0, pool 0 | 1.000 |
| guarantors | indenture | 57 | 37 | 10 | calibration 3, dev 7, heldout 0, pool 0 | 0.730 |
| holder | rights_instrument | 47 | 28 | 15 | calibration 5, dev 9, heldout 1, pool 0 | 0.464 |
| incorporators | articles_of_incorporation | 51 | 33 | 8 | calibration 3, dev 5, heldout 0, pool 0 | 0.758 |
| instrument_kind | rights_instrument | 47 | 28 | 27 | calibration 9, dev 17, heldout 1, pool 0 | 0.357 |
| last_amended_date | bylaws | 33 | 17 | 9 | calibration 0, dev 9, heldout 0, pool 0 | 0.471 |
| maturity_date | indenture | 57 | 36 | 4 | calibration 2, dev 2, heldout 0, pool 0 | 0.889 |
| officer_title | officer_certificate | 59 | 39 | 24 | calibration 12, dev 12, heldout 0, pool 0 | 0.385 |
| organizers | certificate_of_formation | 0 | 0 | 0 | calibration 0, dev 0, heldout 0, pool 0 | - |
| principal | powers_of_attorney | 26 | 16 | 16 | calibration 7, dev 9, heldout 0, pool 0 | 0.125 |
| principal_amount | indenture | 57 | 32 | 11 | calibration 4, dev 7, heldout 0, pool 0 | 0.656 |
| prior_entity_name | charter_amendment | 72 | 52 | 2 | calibration 1, dev 1, heldout 0, pool 0 | 0.962 |
| registered_agent | articles_of_incorporation | 51 | 34 | 24 | calibration 8, dev 14, heldout 2, pool 0 | 0.294 |
| registered_agent | certificate_of_formation | 0 | 0 | 0 | calibration 0, dev 0, heldout 0, pool 0 | - |
| resolutions | board_resolution | 17 | 3 | 3 | calibration 0, dev 1, heldout 2, pool 0 | 0.333 |
| rights_agent | rights_instrument | 47 | 27 | 1 | calibration 0, dev 1, heldout 0, pool 0 | 0.963 |
| securities_covered | rights_instrument | 47 | 27 | 26 | calibration 8, dev 18, heldout 0, pool 0 | 0.074 |
| securities_series | indenture | 57 | 37 | 29 | calibration 12, dev 16, heldout 1, pool 0 | 0.216 |
| subsidiaries | subsidiary_list | 53 | 41 | 41 | calibration 13, dev 20, heldout 8, pool 0 | 0.024 |
| subsidiary_jurisdictions | subsidiary_list | 53 | 41 | 39 | calibration 12, dev 19, heldout 8, pool 0 | 0.122 |
| trustee | indenture | 57 | 38 | 38 | calibration 17, dev 20, heldout 1, pool 0 | 0.237 |

## correspondence

Verified documents: 1000 (calibration 356, dev 201, heldout 249, pool 194); unverified, not used: 0.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| action_items | entity_list | class | 1000 | 410 | 143 | 77 | 112 | 78 | 0/0/410 | 0.590 | 0.590 | (empty) |
| additional_recipients | entity_list | class | 1000 | 377 | 132 | 78 | 100 | 67 | 0/0/377 | 0.623 | 0.623 | (empty) |
| communication_date | date | class | 1000 | 628 | 222 | 116 | 169 | 121 | 0/0/628 | 0.372 | 0.372 | (empty) |
| communication_type | label | class | 300 | 300 | 95 | 89 | 68 | 48 | 0/0/300 | 0.147 | 1.000 | string of 6 chars, sha256:b492cc125e55 |
| content_topic | label | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/1000/0 | 0.537 | 0.556 | string of 16 chars, sha256:753e93c7763e |
| demand_amount | money | class | 1000 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 1.000 | 1.000 | (empty) |
| intent | label | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/1000/0 | 0.221 | 0.395 | string of 7 chars, sha256:8869ad22943e |
| keywords | entity_list:name | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/1000/0 | 0.004 | 0.012 | list of 5, sha256:77b9376af296 |
| recipient | name | class | 1000 | 744 | 253 | 147 | 189 | 155 | 0/0/744 | 0.256 | 0.257 | (empty) |
| sender | name | class | 1000 | 872 | 309 | 171 | 223 | 169 | 0/0/872 | 0.128 | 0.132 | (empty) |
| sentiment_label | label | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/1000/0 | 0.566 | 0.589 | string of 7 chars, sha256:9d3b02424c51 |
| subject_matter | free_text | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/1000/0 | 0.143 | 0.155 | string of 43 chars, sha256:381c0a049338 |
| urgency | label | class | 1000 | 1000 | 356 | 201 | 249 | 194 | 0/0/1000 | 0.876 | 0.876 | string of 7 chars, sha256:82f552a6a429 |

## insurance_claim

Verified documents: 1100 (calibration 383, dev 229, heldout 280, pool 208); unverified, not used: 0.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| adjuster | name | class | 1100 | 150 | 53 | 31 | 38 | 28 | 0/150/0 | 0.864 | 0.864 | (empty) |
| claim_checklist | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| claim_number | id | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.001 | 0.005 | string of 15 chars, sha256:3ca68b1d7630 |
| claim_type | label | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.545 | 1.000 | string of 6 chars, sha256:69b7c75b4a02 |
| claimed_amount | money | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.073 | 0.161 | string of 4 chars, sha256:95d90d488a0d |
| cms_source_table | label | class | 536 | 536 | 208 | 123 | 91 | 114 | 0/0/536 | 0.254 | 1.000 | string of 3 chars, sha256:73bd1574fdf0 |
| coverage_determination | label | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.600 | 0.913 | string of 8 chars, sha256:70ab47ec8fbd |
| damages_description | free_text | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.044 | 0.053 | string of 68 chars, sha256:7dfdce8528f2 |
| date_filed | date | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.006 | 0.018 | string of 10 chars, sha256:9ab1bf1849ce |
| date_of_loss | date | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.005 | 0.019 | string of 10 chars, sha256:d66a031c59cf |
| denial_reasons | entity_list:free_text | class | 1100 | 36 | 13 | 9 | 8 | 6 | 0/36/0 | 0.967 | 0.967 | (empty) |
| insured_party | name | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.004 | 0.014 | string of 13 chars, sha256:44298f064468 |
| insurer | name | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.545 | 0.789 | string of 12 chars, sha256:315537518d64 |
| intent | label | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.545 | 0.864 | string of 17 chars, sha256:eea66e1e5138 |
| keywords | entity_list:name | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.001 | 0.005 | list of 7, sha256:ea21fbb374ff |
| policy_number | id | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.002 | 0.005 | string of 16 chars, sha256:0f7ad42b2371 |
| subject_matter | free_text | class | 1100 | 1100 | 383 | 229 | 280 | 208 | 0/1100/0 | 0.002 | 0.006 | string of 62 chars, sha256:bc5b374cea06 |
| supporting_documents | entity_list | class | 1100 | 1094 | 381 | 229 | 278 | 206 | 0/1094/0 | 0.178 | 0.345 | list of 1, sha256:551182defaef |

## merger_agreement

Verified documents: 150 (calibration 34, dev 57, heldout 59, pool 0); unverified, not used: 2.

| Field | Type | Scope | Labelled | Valued | Valued calibration | Valued dev | Valued heldout | Valued pool | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share | Dominant value |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| acquirer | name | class | 29 | 29 | 1 | 26 | 2 | 0 | 0/0/29 | 0.034 | 0.172 | string of 16 chars, sha256:b2952fda73b1 |
| agreement_date | date | class | 42 | 42 | 0 | 42 | 0 | 0 | 0/0/42 | 0.048 | 0.095 | string of 10 chars, sha256:f4bec44e4df9 |
| document_name | name | class | 51 | 51 | 4 | 38 | 9 | 0 | 0/0/51 | 0.863 | 0.863 | string of 28 chars, sha256:4c6322abd824 |
| effective_date | date | class | 67 | 23 | 3 | 12 | 8 | 0 | 0/0/23 | 0.657 | 0.672 | (empty) |
| effective_time | free_text | class | 58 | 55 | 1 | 54 | 0 | 0 | 0/0/55 | 0.052 | 0.086 | (empty) |
| exchange_ratio | free_text | class | 45 | 17 | 0 | 15 | 2 | 0 | 0/0/17 | 0.622 | 0.667 | (empty) |
| financial_advisors | entity_list:name | class | 54 | 54 | 0 | 53 | 1 | 0 | 0/0/54 | 0.037 | 0.074 | list of 2, sha256:bce913fe9db5 |
| governing_law | name | class | 50 | 50 | 4 | 37 | 9 | 0 | 0/0/50 | 0.800 | 0.800 | string of 17 chars, sha256:d921ec48259c |
| intent | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| keywords | entity_list:name | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| legal_counsel | entity_list:name | class | 30 | 30 | 0 | 29 | 1 | 0 | 0/0/30 | 0.100 | 0.167 | list of 2, sha256:ac121edc4548 |
| maud_clause_labels | free_text | class | 150 | 150 | 34 | 57 | 59 | 0 | 0/150/0 | 0.007 | 0.033 | string of 8185 chars, sha256:2d1b1da37170 |
| maud_clauses | entity_list:free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| merger_consideration | label | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| merger_sub | entity_list:name | class | 51 | 44 | 1 | 43 | 0 | 0 | 0/0/44 | 0.137 | 0.157 | (empty) |
| outside_date | date | class | 30 | 30 | 0 | 30 | 0 | 0 | 0/0/30 | 0.067 | 0.133 | string of 10 chars, sha256:5ce8fdc631b0 |
| parent_termination_fee | money | class | 41 | 16 | 0 | 16 | 0 | 0 | 0/0/16 | 0.610 | 0.610 | (empty) |
| parties | entity_list:name | class | 49 | 49 | 0 | 49 | 0 | 0 | 0/0/49 | 0.020 | 0.082 | list of 3, sha256:68a4ae4a67d7 |
| per_share_cash_amount | money | class | 47 | 29 | 1 | 27 | 1 | 0 | 0/0/29 | 0.383 | 0.447 | (empty) |
| signatories | entity_list:name | class | 55 | 55 | 0 | 54 | 1 | 0 | 0/0/55 | 0.018 | 0.091 | list of 2, sha256:2164f8159862 |
| subject_matter | free_text | class | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | - | - | - |
| target | name | class | 24 | 24 | 1 | 21 | 2 | 0 | 0/0/24 | 0.042 | 0.208 | string of 11 chars, sha256:16bc6ddf1eb3 |
| target_termination_fee | money | class | 43 | 43 | 0 | 42 | 1 | 0 | 0/0/43 | 0.047 | 0.116 | string of 12 chars, sha256:bf91ee646916 |
