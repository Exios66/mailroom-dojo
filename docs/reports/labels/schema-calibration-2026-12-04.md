# Schema calibration, 2026-12-04

Written by `packages/labels/scripts/derive_schemas.py --calibrate`; do not edit by hand. The JSON file of the same name holds every setting.

## Method

- 972 settings of the family policy (every combination of the grid in `derivation-rules.yaml`).
- 200 bootstrap resamples (documents drawn with replacement within each subclass, per field), seed 20261204.
- Choice: fewest distinct effective schemas with every add at or above min_stability; ties to the setting nearest the current policy; an add is stable at 0.8 or more.
- Held fixed: class cores, family memberships, dominant shares, dependence between fields.
- Fewest distinct schemas favours strict settings whenever they remove adds: read the settings table before copying a choice.

## Choice

| key | current | chosen |
|:--|--:|--:|
| family_min_share_gap | 0.15 | 0.15 |
| family_min_lift | 1.5 | 1.5 |
| family_member_min_share | 0.3 | 0.3 |
| family_member_quorum | 0.5 | 0.5 |
| family_member_min_docs | 3 | 3 |
| family_max_adds | 3 | 3 |
| subclass_max_adds | 1 | 1 |

Distinct effective schemas at the choice: 7. The current policy matches the choice.

## At the choice

### contract

25 subclasses, 1 distinct effective schemas.

No families.

### corporate_record

10 subclasses, 2 distinct effective schemas.

- Family `certified_records` (bylaws, officer_certificate): adds none.
  - candidate `certified_matter`: share 0.948718 against 0.0, blocked by free_text, unconfirmed_by_truth, no_contract.
  - candidate `certifying_officer`: share 0.559322 against 0.0, blocked by unconfirmed_by_truth, no_contract.
  - candidate `last_amended_date`: share 0.6 against 0.0, blocked by too_little_truth, unconfirmed_by_truth, no_contract.
  - candidate `officer_title`: share 0.615385 against 0.0, blocked by too_little_truth, unconfirmed_by_truth, no_contract.

### correspondence

8 subclasses, 1 distinct effective schemas.

No families.

### insurance_claim

6 subclasses, 1 distinct effective schemas.

- Family `medicare` (carrier, inpatient, outpatient, pde): adds none.
  - candidate `cms_source_table`: share 1.0 against 0.0, blocked by free_text, unconfirmed_by_truth, near_constant, no_contract.
- Family `property_casualty` (auto, property): adds none.
  - candidate `adjuster`: share 0.3 against 0.0, blocked by no_contract; stability with a contract 1.0.

### merger_agreement

5 subclasses, 2 distinct effective schemas.

No families.

## Settings with the fewest distinct schemas

| distinct | family adds | subclass adds | min stability | stable | distance | values |
|--:|--:|--:|--:|:--|--:|:--|
| 7 | 0 | 0 | None | yes | 0 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.1, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.25, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.2, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.34, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=2, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=0 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=3, family_max_adds=4, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.5, family_member_min_docs=5, family_max_adds=3, subclass_max_adds=1 |
| 7 | 0 | 0 | None | yes | 1 | family_min_share_gap=0.15, family_min_lift=1.5, family_member_min_share=0.3, family_member_quorum=0.67, family_member_min_docs=3, family_max_adds=3, subclass_max_adds=1 |

Distinct schema counts over all settings: [7].
