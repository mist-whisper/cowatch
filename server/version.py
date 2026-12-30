"""The app's version: the one place it is written. tools/build_windows.ps1 reads it from this
line (the installer's name and version), the settings page and the tray menu show it, and
server/updates.py compares it with GitHub's latest release. A release tag (v0.3.0) must match it;
the release workflow checks that.

This fork adds a -zh.N suffix: the three numbers are the upstream release it is based on, and
zh.N counts this fork's own (Simplified Chinese) builds of that base. 0.4.1-zh.1 is the first
Chinese build on upstream 0.4.1; a fork-only fix would be 0.4.1-zh.2, and syncing upstream
0.4.2 would start again at 0.4.2-zh.1. Preview builds on the preview branch add
-preview.M after the zh.N suffix and are published as GitHub prereleases."""

VERSION = "0.4.1-zh.20-preview.2"
