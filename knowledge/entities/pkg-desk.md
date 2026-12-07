---
title: mailroom_desk (packages/desk)
type: entity
created: '2026-11-19'
updated: '2026-11-19'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/desk
lifecycle: built
relations:
- target: cfg-review
  type: references
  confidence: extracted
  because: path string in mailroom_desk/__init__.py, mailroom_desk/errors.py, mailroom_desk/models.py (+2 more files)
- target: pkg-labels
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-labels' in packages/desk/pyproject.toml; imports mailroom_labels in mailroom_desk/corrections.py, mailroom_desk/desk.py, mailroom_desk/export.py (+1 more files)
- target: pkg-record
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-record' in packages/desk/pyproject.toml; imports mailroom_record in mailroom_desk/corrections.py, mailroom_desk/desk.py, mailroom_desk/export.py (+5 more files)
---

# mailroom_desk (packages/desk)

Built package at `packages/desk/` (`94be7f7b`). Distribution `mailroom-desk`, import name `mailroom_desk`.

Description (pyproject): The human review desk of the Mailroom: review rules, queue and audit, event-sourced on the run record.
