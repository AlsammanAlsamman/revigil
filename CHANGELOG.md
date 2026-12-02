# Changelog

## 0.1.0 (unreleased)

First public release, split out of ReviewerManager.

- Installable with pip (`pip install revigil[all]`) and as a Windows program (`Revigil.exe`), with a cross-platform tray (pystray) instead of the PowerShell tray.
- Workspace setting (`--workspace`, `REVIGIL_WORKSPACE`, Settings) instead of paths inside the source tree; data in the standard per-OS folder.
- Reviewer agreement on first start: manuscripts are confidential, most journals forbid cloud AI, the reviewer is responsible.
- Local AI through Ollama with benchmarked open models (default chosen by `benchmarks/run.py`); cloud AI (Claude Code) is off by default and needs a per-article confirmation.
- New check: local AI reading (abstract against results, support for each claim, citations that do not fit).
- Fixes: folders with spaces when opening or forwarding mail; concurrent polls and dashboard edits losing mail events or sending alerts twice; a double click starting a check twice; plain numbers counted as citations; P values with a trailing zero checked too loosely; old mail coming back as new after 20,000 messages; 500 errors on bad numbers; LibreOffice not found on Windows; placeholder due dates listed as due; DOIs with special characters; logging that could crash on non-Latin text or in the windowed program.
