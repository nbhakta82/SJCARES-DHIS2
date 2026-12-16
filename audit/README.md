# Audit: how the SJCARES Registry on DHIS2 was built

The DHIS2 version of the SJCARES Registry was built by Nickhill Bhakta (St. Jude Global) working with an AI coding
assistant (Claude Code, Anthropic models Claude Opus). Everything the assistant was asked, said and did is kept here, so
that anyone can check how the package, the checks, the tutorial and the video came about.

| File | What it holds |
|---|---|
| [development-log.md](development-log.md) | A readable summary: each request, what was done, what was decided and what was tested |
| [prompts.md](prompts.md) | Every prompt typed to the assistant, word for word, with the time (UTC) |
| [transcript.md](transcript.md) | Everything in order: prompts, the assistant's messages, every command it ran and every file it wrote or changed (long ones cut), and the start of each result |
| [subagents.md](subagents.md) | The helper agents the assistant started (for example, to read the St. Jude registry web page): the brief and the report |
| [export_audit.py](export_audit.py) | Rebuilds the three files above from the assistant's own session logs. Run `python3 audit/export_audit.py` after each working session |

## What is left out, and why

- **Removed automatically:** e-mail addresses, passwords and tokens (for example the local database password, which
  was generated at random), and authorisation headers. One practice record in the local test server used the
  author's name; its birth date and record number are removed. "district" is DHIS2's published default password for a
  local test server and is kept.
- **Not included:** the assistant's hidden reasoning, the system's own instructions to the assistant, images
  (screenshots are marked `[image]`), and the full text of very long commands or results (each cut is marked). The
  complete files are in this repository.
- **No patient data.** All screens and examples come from a local test server with one made-up patient
  (SJC-000002, "Test Patient").

## Version history

This folder is a git repository. Its history is kept outside OneDrive, in `~/DHIS2-registry-versions.git`, because
OneDrive can damage git's internal files while synchronising. The folder holds only a small `.git` file that points
there. To see the history: `git log --oneline` in the project folder.
