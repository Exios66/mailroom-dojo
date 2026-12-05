# Notebooks

Jupyter notebooks that explore the committed data of this workspace. Each lives in its own
folder with a README. The analysis code they run lives in a tested package module, never in
the notebook: a notebook only loads, calls and renders.

| Folder | What it is |
| --- | --- |
| `label-eda/` | Label EDA and label review for every document class: shape, completeness, quality flags, the extraction schemas against the labels, field and CUAD clause co-occurrence, families, MAUD deal points, revision diffs and planning a new label set (`mailroom_labels.eda`) |

## Rules

- **Commit notebooks without outputs.** Clear every output before you commit
  (`jupyter nbconvert --clear-output --inplace <notebook>`, or "Clear All Outputs" in the
  editor). `packages/labels/tests/test_eda_notebook.py` fails on an output, an execution count, a
  machine path or a function defined in a cell.
- **Never count, show or return the held-out split.** The label notebooks read labels through
  `mailroom_labels.eda`, which loads a revision whole, leaves the documents of the sets the
  evidence rules exclude (`heldout`, `heldout-retired`) out of every count and output, and
  refuses a request for one of those sets or documents.
- **Public repository.** Outputs show counts, shares, field names, ids, hashes and value
  tokens, never document text, span or answer text, or names. Do not paste outputs into issues
  or pull requests unless they are counts.
- No network, no model call, no paid run. Writing anything (for example a new label set) needs a
  flag a person sets in the notebook.

## Environment

The notebooks need the `notebooks` extra of the labels package (JupyterLab, ipykernel,
nbconvert, nbformat, pandas, matplotlib). It is not part of `make install`, and CI never installs
it or runs a notebook; CI only checks the committed notebook file.

From the workspace root:

```bash
make install          # once: .venv with every package and the dev tools
make notebooks-env    # adds the notebooks extra to .venv and registers the "mailroom-dojo (.venv)" kernel
.venv/bin/jupyter lab docs/notebooks/label-eda/label-eda.ipynb
```

`make notebooks-env` runs `.venv/bin/python -m pip install -e "packages/labels[notebooks]"` and
`.venv/bin/python -m ipykernel install --sys-prefix --name mailroom-dojo`. In an editor such as
VS Code, pick the `.venv` interpreter or the "mailroom-dojo (.venv)" kernel. Start Jupyter from
the workspace root or anywhere under it: the notebook finds the root itself (`find_root`).

To run a notebook headless, without touching the committed file, write the executed copy outside
the repository:

```bash
.venv/bin/jupyter nbconvert --to notebook --execute docs/notebooks/label-eda/label-eda.ipynb \
    --output-dir <scratch folder> --ExecutePreprocessor.timeout=600
```
