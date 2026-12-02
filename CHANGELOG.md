# Changelog

## 0.3.0 (2026-12-02)

- Use your AI app instead of an API key: Revigil opens **Claude Code**, **OpenAI Codex CLI**, or any command-line AI tool you name (Gemini CLI, aider, ...) in a console window inside the article's folder, with a review prompt, as ReviewerManager did. It uses your normal subscription. API keys are now optional, used only for the AI reading inside Revigil.
- New **Open in an AI app…** button on the article page; the Process step offers every app that is set up.
- The same safeguards apply to the apps: provider warning (including the consumer terms of personal plans), agreement, per-article confirmation with the journal's name typed, and a record of each use.
- The review prompt is app-neutral. It uses the workspace's `.claude/skills/peer-review/SKILL.md` when present.

## 0.2.0 (2026-12-02)

- Optional cloud AI: **Claude** (Anthropic), **ChatGPT** (OpenAI) and **DeepSeek**, with your own API key (`pip install "revigil[cloud]"`, included in `[all]`). Off by default. Each provider needs its own agreement: a provider-specific warning (where the data goes, retention, training), ticked statements and a typed sentence. Every article needs a confirmation that the journal allows it, with the journal's name typed. Each use is recorded in `cloud_ai_log.jsonl` and in the article's `checks/cloud_consent.jsonl`, and a call without consent is refused in code.
- Claude Code handover (the Process step) now uses the same Claude agreement and per-article confirmation.
- Reviewer agreement version 2 (describes the cloud options); it is shown again once.

## 0.1.0 (2026-12-02)

First public release, split out of ReviewerManager.

- Installable with pip (`pip install revigil[all]`) and as a Windows program (`Revigil.exe`), with a cross-platform tray (pystray) instead of the PowerShell tray.
- Workspace setting (`--workspace`, `REVIGIL_WORKSPACE`, Settings) instead of paths inside the source tree; data in the standard per-OS folder.
- Reviewer agreement on first start: manuscripts are confidential, most journals forbid cloud AI, the reviewer is responsible.
- Local AI through Ollama with benchmarked open models (default chosen by `benchmarks/run.py`); cloud AI (Claude Code) is off by default and needs a per-article confirmation.
- New check: local AI reading (abstract against results, support for each claim, citations that do not fit).
- Fixes: folders with spaces when opening or forwarding mail; concurrent polls and dashboard edits losing mail events or sending alerts twice; a double click starting a check twice; plain numbers counted as citations; P values with a trailing zero checked too loosely; old mail coming back as new after 20,000 messages; 500 errors on bad numbers; LibreOffice not found on Windows; placeholder due dates listed as due; DOIs with special characters; logging that could crash on non-Latin text or in the windowed program.
