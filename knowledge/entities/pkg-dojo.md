---
title: mailroom_dojo (packages/dojo)
type: entity
created: '2026-11-18'
updated: '2026-12-07'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/dojo
lifecycle: built
relations:
- target: cfg-backends
  type: references
  confidence: extracted
  because: path string in mailroom_dojo/run_layer/backends.py
- target: cfg-clients-mailroom-dataset
  type: references
  confidence: extracted
  because: path string in mailroom_dojo/cli.py, mailroom_dojo/fit.py
- target: cfg-prices
  type: references
  confidence: extracted
  because: path string in mailroom_dojo/run_layer/__init__.py, mailroom_dojo/run_layer/backends.py, mailroom_dojo/run_layer/evaluated_models.py (+1 more files)
- target: pkg-common
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-common' in packages/dojo/pyproject.toml; imports mailroom_common in mailroom_dojo/cli.py, mailroom_dojo/fit.py, mailroom_dojo/gold_gate/cells.py (+14 more files)
- target: pkg-record
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-record' in packages/dojo/pyproject.toml; imports mailroom_record in mailroom_dojo/runs/record_reader.py
---

# mailroom_dojo (packages/dojo)

Built package at `packages/dojo/` (`d52856f1`). Distribution `mailroom-dojo`, import name `mailroom_dojo`.

Description (pyproject): Deterministic scoring for the Mailroom: field-type scorers, label folding and client scoring profiles.
