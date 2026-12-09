# Backends

One profile per launch path (design, "The launcher and backends"; R5), read by
`mailroom_dojo.run_layer.load_backend_profiles` (issue #49, D5) and, later, by the launcher.

- `default.yaml`: the backend a run spec gets when it names none: **`openrouter`**. The launcher
  will use it; `load_backend_profiles` reads and checks it (it must name a profile here) and
  returns it as `BackendProfiles.default`. The Dojo scores a run by the backend label in its run
  header, never by this pointer.
- `<name>.yaml` (schema `mailroom.backend-profile/v1`; the file name is the profile's `name`,
  which is the run header's backend label): provider, base URL, the **names** of the
  environment variables for the base URL and the key (never a key), the default and judge
  model, the models a run may call (`api_models`: a non-empty list, or `null` for no closed
  list: any model the price sheet prices or, on a profile with no price sheet, any model the run
  spec names; OpenRouter's and Compose's are `null`; an empty list is refused, since it would
  allow no model), optionally `sandbox_considered` (informational only,
  never a limit: OpenRouter's lists the 16 models the sandbox evaluated, each priced in
  `token-prices.v2.yaml`), the price sheet, and optionally `endpoints` (the API paths a run calls
  and how each bills: OpenRouter's `chat` at `/api/v1/chat/completions`, `input_output`, and
  `decisions` at `/api/alpha/decisions`, `input_only`; a `decisions` endpoint billed any other
way is refused) and `role_models` (each role's default
  model, endpoint and the sandbox file it comes from; `default` and `judge` must equal
  `default_model` and `judge_model`). The format is in the module docstring of
  `packages/dojo/src/mailroom_dojo/run_layer/backends.py`.

| Profile | Billed | Price sheet |
|:--|:--|:--|
| `openrouter.yaml` | per call | `config/prices/token-prices.v2.yaml` |
| `modal-vllm.yaml` | per serving window | none (not priced per token) |
| `compose.yaml` | no | none |
| `local.yaml` | no | none |

`openrouter.yaml`, `modal-vllm.yaml` and `local.yaml` mirror the sandbox's
`config/profiles/` (local-mailroom-sandbox at `efb11c55dea4`). `compose.yaml` and `local.yaml`
are a proposal for the owner to confirm: no run on either path has been recorded here yet. A
profile is configuration: no agent, prompt or policy names a model; the agent-to-model map stays
in the run spec. `role_models` are launcher defaults (the launcher will read them, project 6) that
a run spec overrides; the Dojo never reads them, and scores a run by the models its record names.

OpenRouter's role defaults (local-mailroom-sandbox at `efb11c55dea4`): `default`
`qwen/qwen3.5-9b` and `judge` `deepseek/deepseek-v4-flash` (`config/profiles/openrouter.yaml`),
`engine` `qwen/qwen3.7-flash` (`config/autoresearch/mailroom-v2/base.yaml`), and on the
Decisions API `decision_reviewer` `openai/gpt-6-luna-decisions` (`config/decisions/LINEAGE.yaml`:
question set family `reviewer_decisions`, production 2.0.0, frontrunner 3.1.0; candidate
`typesafe/jev-1.14`) and `extraction_gate` `openai/gpt-6-luna-decisions` (question set
`extraction_gate_v1.3.0`, `config/autoresearch/levers.yaml`). Every one is priced in the newest
sheet on its endpoint (checked by `packages/dojo/tests/test_run_layer_backends.py`).
