---
title: mailroom_dictionaries (packages/dictionaries)
type: entity
created: '2026-11-18'
updated: '2026-11-18'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/dictionaries
lifecycle: built
relations:
- target: pkg-common
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-common' in packages/dictionaries/pyproject.toml; imports mailroom_common in mailroom_dictionaries/dictionary.py, mailroom_dictionaries/glossary.py, mailroom_dictionaries/lock.py
---

# mailroom_dictionaries (packages/dictionaries)

Built package at `packages/dictionaries/` (`408949e9`). Distribution `mailroom-dictionaries`, import name `mailroom_dictionaries`.

Description (pyproject): Versioned controlled vocabularies, taxonomies and the glossary for the Mailroom, with a validating loader.
