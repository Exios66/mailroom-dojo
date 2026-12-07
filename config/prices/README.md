# Prices

The price sheets the cost layers read (issue #49, D5) and, later, the launcher's spend gate.

- `token-prices.v<N>.yaml`: the token price sheet, read by
  `mailroom_dojo.run_layer.load_price_sheet`. Per model id (as the record's `model_call` events
  name it), one or more tiers of USD rates per `per_tokens` tokens: `input`, `output` and an
  optional `cached_input`. A tier applies from `from_tokens_in` prompt tokens of one call
  upward, so rates that change above a prompt-size threshold are two tiers. The format and the
  pricing rule are in the module docstring of
  `packages/dojo/src/mailroom_dojo/run_layer/prices.py`.
- Every figure priced from a sheet has cost basis `token_price_estimate`; it is never compared
  with a billed (`billed_incl_cold`) or metered (`busy_window`) figure.
- A released version is never edited in place: a change is a new `token-prices.v<N+1>.yaml`
  with its `version` bumped. The sheet's content hash goes on every run-layer card.
- A model the sheet does not list is reported as cost missing (`no_price_for_model`), never as
  zero. `token-prices.v1.yaml` lists no model yet: no price in it has been checked against a
  provider's published sheet.
