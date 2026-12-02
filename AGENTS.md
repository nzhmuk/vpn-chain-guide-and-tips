# Instructions for AI assistants

This file is read by AI coding assistants working in this repository. Follow it for every change. When you learn a convention that isn't written here and isn't obvious from the code, add it to this file in the same change.

## What this repository is

A guide and scripts for a two-server VPN for users in Russia: phones → RU server (AmneziaWG, installed by the AmneziaVPN app) → Xray TPROXY → VLESS + REALITY → exit server abroad. Both servers are built from scratch by following the guide. Readers are not necessarily technical: they follow it step by step.

```text
README.md, README.ru.md   short landing page: what it is, links to docs, quick start
docs/X.md, docs/X.ru.md   setup, scripts reference, troubleshooting, maintenance, MAX protection
scripts/                  the user-facing scripts (copied to the servers or run locally)
plan-b/                   fallback: phones connect with VLESS + REALITY instead of AmneziaWG
                          (README.md / README.ru.md, configure-ru.sh, vpn-users.sh)
tools/check-docs.py       documentation checker (covers docs/ and plan-b/), run it after any docs change
.github/workflows/        GitHub Actions: checks.yml (docs checker, syntax checks), names.yml (branch,
                          PR title and commit names in pull requests)
.githooks/commit-msg      local check of the commit subject (git config core.hooksPath .githooks)
```

The same checks run on GitHub, so a change that skips them shows up as a failed run. If you add a new automatic check, add it to `.github/workflows/checks.yml` too.

## Documentation: two languages, always in sync

- Every page exists in English (`X.md`) and Russian (`X.ru.md`). **Any change to one must be made to the other in the same change.** Never leave one language behind, not even "for later".
- Keep pairs structurally identical: same headings in the same order, same tables with the same rows, same code blocks.
- Don't translate: commands, file names, paths, placeholders (`RU_IP`, `EXIT_SNI`, `NAME`...), anything a script prints (`Done`, `GOOD (same network)`, error messages). Readers match these against their terminal.
- Russian pages link to Russian pages (`setup.ru.md`) and to Russian section anchors (`#шаг-5-выберите-сайты-для-маскировки`). English pages link to English ones.
- Every page starts with the language switcher (`**English** | [Русский](X.ru.md)` or `[English](X.md) | **Русский**`) and a link back to the README in the same language.
- If you rename a heading, search all pages for links to its old anchor and fix them.
- **After any docs change, run `python3 tools/check-docs.py` and fix everything it reports before finishing.** It checks links, anchors, translation pairs and that pairs have the same number of headings, code blocks and table rows.

Where things belong:

| Change | Update |
| --- | --- |
| A script's arguments, flags, behavior or files it writes | `docs/scripts*.md` |
| A new or changed error message in a script | The error table in `docs/troubleshooting*.md` |
| A new setup step or a changed command in a step | `docs/setup*.md`, and the quick start in both READMEs if it's affected |
| A new script | Repository layout in both READMEs, `docs/scripts*.md`, `setup*.md` if it's part of setup |

- **Every step that uses a script also lists the manual steps** in a `<details>` block ("▸ Manual steps" / "▸ Вручную"), so the reader can do it by hand. When a script's behaviour changes, update its manual block too.
- Plan B (`plan-b/`) is a complete from-scratch path, but steps shared with the main guide (servers, SSH, exit server, phones, tests) link to `docs/setup*.md` instead of being repeated. Keep Plan B working; new features go into the main approach. The tag `vless-entry-v1` is the frozen snapshot of the old main guide.
- The RU server in the main approach has no camouflage site (no REALITY inbound). Only the exit server has one (`EXIT_SNI`); `RU_SNI` exists only in Plan B.

Style: short sentences, one idea per sentence. Each step says **where** to run it, the commands, and what the reader should **see**. Explanations of *why* go into `<details>` blocks so the main path stays short.

## Scripts

- Languages: `setup-server.sh`, `configure-exit.sh`, `awg-monitor.sh` and the Plan B scripts are Bash; `configure-ru-awg.py` and `diagnose.py` are Python.
- Xray configs always set `"log": {"access": "none"}`: without it Xray writes every connection (which sites people visit) to the system journal. The owner prefers Python for large or complex scripts: when a Bash script grows complex, propose converting it rather than adding more Bash (and more Python snippets embedded in Bash).
- Bash scripts use `set -euo pipefail`. Watch out for commands that legitimately fail under `set -e` (`read` at end of input, `grep` with no match): add `|| true` where failure is expected.
- `diagnose.py` holds all diagnostics, including finding (`scan`, runs on the user's computer, also on Windows) and testing (`check`) camouflage sites. Standard library only (Python 3.7+), no `pip install`. A failed check must not stop the others.
- `diagnose.py` must not change the live config or restart Xray, except in `watch`. New checks go into the temporary test Xray it starts, never into the running one.
- Every script must be safe to run again: reuse existing keys and users, never silently regenerate them.
- Anything that changes the Xray config must: write `config.new.json` → test it with `xray run -test` → back up the old `config.json` → move the new one into place → restart Xray. If the test fails, the live config must stay untouched. Follow the existing scripts.
- Scripts are copied flat into root's home folder on the servers, so their usage messages say `bash NAME.sh` / `python3 diagnose.py`. The docs show `python3 scripts/diagnose.py scan` for the one command that runs on the user's computer from the repository root.
- Error messages start with `ERROR:` and say what to do next.

## Testing: the owner runs the scripts, not you

- **Don't run or test the VPN scripts locally**: no downloading Xray, no stub binaries, no local test servers. **Don't touch the live servers** (no SSH commands) unless the owner explicitly asks in that conversation.
- Review script changes **by reading them only**. Don't run anything against the scripts, not even syntax checks (`bash -n`, `py_compile`, `shellcheck`): GitHub Actions runs those after the owner pushes. `tools/check-docs.py` is fine to run: it only reads the docs.
- Finish every script change with **instructions for the owner**: which files to copy to which server, the exact commands, what each should print, and what to send back if it doesn't.

## Privacy and secrets

- Never put real IPs, keys, UUIDs, bridge links, user keys or personal data in the repository. Examples use documentation IPs (`203.0.113.x` for the RU server, `198.51.100.x` for the exit server), `example.com` / `example.ru` domains, and user names like `alice`, `bob`.
- Don't add details that reveal the author's own setup (cities, providers, countries actually used).
- `.gitignore` blocks scan results and config backups. Don't weaken it.

## Branches, commits and pull requests

- `master` is protected: never push to it. Every change goes through a branch and a pull request, merged with **squash**.
- Branch names: `feature/short-name` (new functionality), `tech/short-name` (refactoring, docs, CI, tooling), `bug/short-name` (fixes). Lowercase, digits, `-`, `.`, `_`.
- Commit subjects and PR titles: `feature: ...`, `tech: ...` or `bug: ...`, then one short line in English (under ~70 characters), imperative mood: `bug: detect the AmneziaWG port after reinstall`. A body only if the change really needs explaining. The PR title becomes the commit on `master`.
- `.github/workflows/names.yml` enforces these names in pull requests; `.githooks/commit-msg` checks commit subjects locally.
- Don't create branches, commit, push or open pull requests unless the user asks.
