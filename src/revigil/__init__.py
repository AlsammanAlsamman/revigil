"""Revigil: the always-on dashboard and mail watcher for ReviewerManager.

It runs in the background (tray icon on Windows), shows what you have reviewed,
watches your mailboxes for review e-mails, runs integrity checks on manuscripts,
and forwards review receipts to Web of Science.

Everything it stores lives outside the repository:
  %LOCALAPPDATA%\\Revigil\\      settings, mail events, logs, lookup cache
  articles/<id>/round-N/checks/  per-article check results (gitignored)
  Windows Credential Manager     mailbox passwords (service "Revigil")
"""
__version__ = "0.3.0"
