# Prompt sets

One folder per prompt set. A run names its prompt set and any overlays, and every model call
records the id and sha256 of the prompt that ran (master design, "Prompt optimization").

## `core_v1/`: specialist prompts built from the core extraction schemas

Status **candidate**: not the default set, and unmeasured until a paired run on the same
documents shows how it scores (ADR-0018). Files:

| File | What it is |
|:--|:--|
| `prompt-set.yaml` | Hand-written: each specialist's role, a one-line description of each subclass, and the output rules every prompt shares. It never names a field. |
| `<class>/core.txt` | Generated: the prompt for a document of the class whose subclass is unknown. It asks for the class core and lists every subclass's source line for a field. |
| `<class>/<subclass>.txt` | Generated: the prompt for one subclass. It asks for that subclass's effective schema (the core, minus its excludes, plus family and subclass adds) with only that subclass's source lines (ADR-0019). |
| `manifest.yaml` | Generated: each prompt's id, agent, file sha256, the effective schema id, hash and fields it asks for, the contracts version and sha256, and the classes that wait. |

Every field line comes from the field contracts
(`config/clients/mailroom-dataset/extraction-schema/contracts.yaml`) and every field list from
the schema lineages beside them; nothing is copied from another repository's prompts. Rebuild
after any schema, contract or `prompt-set.yaml` change, and check:

```bash
.venv/bin/python packages/labels/scripts/build_specialist_prompts.py          # write what changed
.venv/bin/python packages/labels/scripts/build_specialist_prompts.py --check  # make prompts; part of make check
```

Contract and merger agreements have no prompt yet: their cores are placeholders until the MAUD
and CUAD build replaces them (`manifest.yaml`, `waiting`). Editing a generated file by hand
fails the check. Once a set is promoted to the default, it is not changed in place: a change
makes a new set (the next `core_v<N>`) or an overlay.
