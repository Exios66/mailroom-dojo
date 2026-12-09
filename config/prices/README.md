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
  zero. `token-prices.v1.yaml` lists no model: no price in it was checked.
- `token-prices.v2.yaml` (schema `mailroom.token-prices/v2`, the newest; generated, one line per
  model) is **the one OpenRouter price log for chat and decision models**. It prices every model
  with a token price in OpenRouter's two public catalogs, saved 2026-12-07 with no key: the chat
  catalog (`GET /api/v1/models`, 464 models: 438 priced) and the Decisions API catalog
  (`GET /api/v1/models?output_modalities=decisions`, models called through
  `/api/alpha/decisions`; 48 models: 40 priced). No id is in both (the script refuses one that
  is). The catalogs are kept outside the repository; the sheet's `source` names each with the
  SHA-256 of the saved file. Each model carries:
  - `endpoint`: `chat` or `decisions`, and `billing`: `input_only` for a Decisions model (the
    Decisions API bills prompt tokens only: the run layer prices a decisions call on its input
    tokens alone and does not need its output count) or `input_output` for a chat model. The
    loader refuses a Decisions model billed any other way, and the script refuses a Decisions
    catalog row with a completion price (exit 2) rather than price its output;
  - `canonical_slug` (the dated snapshot the id points at today), `context_length` and
    `max_completion_tokens` (null where the catalog gives none or 0);
  - `tiers` from the catalog's `pricing` and `pricing.overrides` (`min_prompt_tokens`), its
    `source` (which catalog) and `checked` date;
  - under `not_applied`, catalog prices that are not per token (web search, images, audio,
    reasoning, per request, one-hour cache writes); the loader keeps them on the model's info
    for the reader and the spend gate, and no call is priced with them;
  - a catalog cache rate of `0` (`input_cache_read` or `input_cache_write`) is recorded as given,
    as a `cached_input` or `cache_write` of 0: the script does not verify that the provider
    really charges nothing for cached tokens, and a cached prompt token is then priced at 0.
- **The skip rule** (one rule, `classify` in the script): a catalog model is priced when its
  prompt and completion prices are finite, neither negative, not both 0, and its overrides are
  prompt-size tiers only. A model whose prompt and completion prices are both 0 is still priced
  when a rate the sheet applies costs money: a paid cached-input rate (`input_cache_read`) or a
  paid prompt-size tier. A cache-write rate alone does not count: it is kept, not applied, so
  that model would be priced at 0 per call. Every other model is listed under the sheet's
  `skipped` with its reason: `free` (both 0 and no other price: its cost is reported missing,
  never zero; 22),
  `per_request_price` (token prices 0 but a price per request; 1), `variable_price` (a negative
  price: a router prices each call; 9), `time_of_day_pricing` (overrides by UTC time window,
  which a sheet without a clock cannot apply; 2) or `unreadable_price` (0). A model id or slug
  that is not `provider/model` in plain characters (no URL, email address or `..` path) is never
  written (0 in these catalogs).
- v2 adds a `cache_write` rate per tier; it is kept but not applied, since the record carries
  no cache-write token count.
- `evaluated-models.yaml` (schema `mailroom.evaluated-models/v1`; format in
  `packages/dojo/src/mailroom_dojo/run_layer/evaluated_models.py`) is the roster of **every
  model the sandbox evaluated or configured** (local-mailroom-sandbox `config/` at
  `efb11c55dea4`): 59 models, 21 chat and 38 decision, each with its roles there, up to five
  files that name it and their count, and its status against the newest sheet: `priced` (52),
  `skipped` with the sheet's reason (6: free or per-request variants) or `not_in_catalog` (1:
  `qwen/qwen-3-7b`, which OpenRouter has never listed, so `last_known` is null). A model is
  never dropped: one that leaves the catalog is flagged `not_in_catalog` with its last known
  price, source and date. The dojo tests check every status against the newest sheet
  (`packages/dojo/tests/test_evaluated_models.py`); add a model here when the sandbox names a
  new one.
- The deployment defaults (which endpoint each role calls and its default model) are in
  `config/backends/openrouter.yaml` (`endpoints`, `role_models`); each role's model is priced in
  the newest sheet on that endpoint.

## Keeping prices current

Refresh **weekly while runs are being priced, and before any paid run or stage gate** that
reports cost (the spend gate reads this sheet):

1. Save both catalogs (public, no key): `GET https://openrouter.ai/api/v1/models` and
   `GET https://openrouter.ai/api/v1/models?output_modalities=decisions`, as JSON files outside
   the repository, named with the date.
2. Check the newest sheet and the roster against them (writes nothing):

   ```bash
   .venv/bin/python -I packages/dojo/scripts/build_price_sheet.py --all --check \
       --catalog <chat.json> --decisions-catalog <decisions.json> \
       --backend config/backends/openrouter.yaml --roster config/prices/evaluated-models.yaml \
       --checked <YYYY-MM-DD>
   ```

   It prints each drift: a changed rate, tier, endpoint, billing, slug, limit or unapplied side
   price (`not_applied`), a model added or removed, a changed skip reason, a named model not
   priced, and each roster model whose status no longer holds (a priced model that left the
   catalog, a model that came back).
   Exit 0: no drift, nothing to do. Exit 1: drift. Exit 2: an input it cannot read, or `--roster`
   without `--all` (the roster is checked against whole catalogs).
3. On drift, write the next version with the same command without `--check` (it writes
   `token-prices.v<N+1>.yaml` and never overwrites), point `config/backends/openrouter.yaml`'s
   `price_sheet` at it, update each roster status the check named (a model that left becomes
   `not_in_catalog` with its last price from the previous sheet as `last_known`), and update the
   counts in this README. Run the dojo suite: the committed-config tests find the newest sheet
   (`mailroom_dojo.run_layer.newest_price_sheet`), check the roster against it and fail until the
   OpenRouter profile's `price_sheet` names it.
