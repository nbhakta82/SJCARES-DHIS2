#!/usr/bin/env python3
"""Export the AI assistant's session logs for this project into readable, redacted Markdown.

    python3 audit/export_audit.py

Reads Claude Code's own session logs for this folder (~/.claude/projects/<this folder>/*.jsonl and their subagents),
merges them, and writes:
  audit/prompts.md      every prompt the person typed, word for word, with the time
  audit/transcript.md   everything in order: prompts, the assistant's messages, every tool call (what it ran or
                        wrote) and the start of each result
  audit/subagents.md    the helper agents the assistant started: the brief it gave and the report it got back
Run it again at any time; the files are rewritten from the logs. Times are UTC.

Redaction (automatic, before anything is written): e-mail addresses, passwords and tokens in any form the patterns
below recognise, HTTP authorisation headers, and the identifying details of one test record. The assistant's hidden
reasoning ("thinking") and the system's own instructions are not included. Long tool inputs and results are cut,
with a note; the full files are in the repository.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "audit"
LOGS = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))
MAX_INPUT, MAX_RESULT = 4000, 700

KEEP_EMAILS = {"noreply@anthropic.com"}
REDACT = [
    (re.compile(r"<system-reminder>.*?</system-reminder>", re.S), ""),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?(?:basic|bearer)\s+)[A-Za-z0-9+/=._-]+"), r"\1[removed]"),
    (re.compile(r"(?i)(basic\s+)[A-Za-z0-9+/]{16,}={0,2}"), r"\1[removed]"),
    (re.compile(r"\b(ghp|gho|ghs|github_pat|sk-ant|sk)[-_][A-Za-z0-9_-]{16,}"), "[token removed]"),
    (re.compile(r"(?i)(connection\.password\s*=\s*)\S+"), r"\1[removed]"),
    (re.compile(r"(?i)(PGPASSWORD=)(?!\"?\$)\S+"), r"\1[removed]"),
    (re.compile(r"(?i)((?:pass(?:word)?|pwd|secret|token)['\"]?\s*[:=]\s*['\"]?)(?!district\b|\[removed|\$|\{|os\.|getpass|None\b|\(hidden\))([^\s'\",})\]]{4,})"),
     r"\1[removed]"),
    # A test record that used a real-looking name: keep the name (the author), drop the birth date and record number.
    (re.compile(r"1982-03-06"), "[date removed]"),
    (re.compile(r"\bfe421\b"), "[removed]"),
]
AUTO = ("<agent-message", "<task-notification", "<side-sessions-event", "<ci-monitor-event")   # automatic, not typed
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def clean(text):
    text = str(text)
    for pat, rep in REDACT:
        text = pat.sub(rep, text)
    return EMAIL.sub(lambda m: m.group(0) if m.group(0) in KEEP_EMAILS else "[e-mail removed]", text)


def cut(text, n):
    text = clean(text).strip()
    return text if len(text) <= n else text[:n] + f"\n… [{len(text) - n:,} more characters not shown]"


def fence(text):
    t = text.replace("```", "ʼʼʼ")
    return f"```\n{t}\n```"


def load(paths):
    seen, recs = set(), []
    for p in paths:
        for line in p.open(encoding="utf-8"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            key = d.get("uuid") or (d.get("type"), d.get("timestamp"), str(d.get("attachment", ""))[:200])
            if key in seen:
                continue
            seen.add(key)
            recs.append(d)
    recs.sort(key=lambda d: d.get("timestamp") or "")
    return recs


def human_text(d):
    """The words the person typed, or None for tool results, system notes and the like."""
    if d.get("type") == "attachment" and d["attachment"].get("type") == "queued_command":
        t = str(d["attachment"].get("prompt") or "").strip()
        if t.startswith(AUTO):
            return None, None
        return t, "sent while the assistant was working"
    if d.get("type") != "user" or d.get("isMeta") or d.get("isCompactSummary"):
        return None, None
    c = d["message"].get("content")
    parts = [c] if isinstance(c, str) else [b.get("text", "") for b in c if b.get("type") == "text"]
    t = "\n".join(p for p in parts if p).strip()
    if not t or t.startswith(AUTO) or t.startswith(("<local-command-caveat>", "[Image:", "Base directory for this skill")):
        return None, None
    if t.startswith(("<command-name>", "<local-command-stdout>", "<bash-input>", "<bash-stdout>")):
        return re.sub(r"<[^>]+>", " ", t).strip(), "a command the person ran themselves"
    return t, None


def tool_input(b):
    i = b.get("input", {})
    name = b.get("name", "")
    if name == "Bash":
        return f"{i.get('description', '')}", i.get("command", "")
    if name in ("Write",):
        return f"write {i.get('file_path', '')}", i.get("content", "")
    if name == "Edit":
        return f"edit {i.get('file_path', '')}", f"--- replace:\n{i.get('old_string', '')}\n--- with:\n{i.get('new_string', '')}"
    if name == "Read":
        return f"read {i.get('file_path', '')}", ""
    if name == "Agent":
        return f"start helper agent: {i.get('description', '')}", i.get("prompt", "")
    return "", json.dumps(i, ensure_ascii=False, indent=1)


def result_text(c):
    if isinstance(c, str):
        return c
    out = []
    for b in c or []:
        if b.get("type") == "text":
            out.append(b["text"])
        elif b.get("type") == "image":
            out.append("[image]")
    return "\n".join(out)


def main():
    if not LOGS.exists():
        sys.exit(f"No session logs found at {LOGS}")
    recs = load(sorted(LOGS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime))
    prompts, lines, n = [], [], 0
    for d in recs:
        ts = (d.get("timestamp") or "")[:19].replace("T", " ")
        text, note = human_text(d)
        if text:
            n += 1
            prompts.append((n, ts, text, note))
            lines.append(f"\n---\n\n## P-{n:02d} · {ts} UTC · prompt{' (' + note + ')' if note else ''}\n\n" + "\n".join(
                "> " + l for l in clean(text).splitlines()))
            continue
        auto = d["attachment"].get("prompt") if d.get("type") == "attachment" and d["attachment"].get("type") == "queued_command" else None
        if auto and str(auto).strip().startswith(AUTO):
            kind = "helper agent report (full text in subagents.md)" if "agent-message" in auto[:20] else "background task notice"
            summ = re.search(r"<summary>(.*?)</summary>", auto, re.S)
            lines.append(f"\n*{ts} · automatic message: {kind}{': ' + clean(summ.group(1)) if summ else ''}*")
            continue
        if d.get("type") == "user" and d.get("isCompactSummary"):
            lines.append(f"\n### {ts} · the conversation was summarised to free space (the summary the assistant "
                         f"continued from)\n\n<details><summary>Summary</summary>\n\n{fence(cut(result_text(d['message']['content']), 20000))}\n\n</details>")
            continue
        if d.get("type") == "user":
            c = d["message"].get("content")
            for b in c if isinstance(c, list) else []:
                if b.get("type") == "tool_result":
                    r = cut(result_text(b.get("content")), MAX_RESULT)
                    if r:
                        lines.append(f"<details><summary>result</summary>\n\n{fence(r)}\n\n</details>")
            continue
        if d.get("type") == "assistant":
            for b in d["message"].get("content", []):
                if b.get("type") == "text" and b["text"].strip():
                    lines.append(f"\n**Assistant** · {ts}\n\n{clean(b['text']).strip()}")
                elif b.get("type") == "tool_use":
                    what, body = tool_input(b)
                    body = cut(body, MAX_INPUT)
                    head = f"- `{b.get('name')}` {clean(what)}"
                    lines.append(head + (f"\n\n{fence(body)}" if body else ""))
    title = "# Audit log: SJCARES Registry on DHIS2\n\nGenerated by `audit/export_audit.py` from the AI assistant's session logs. See `audit/README.md`.\n"
    (OUT / "prompts.md").write_text(title + f"\n## Every prompt, word for word ({len(prompts)})\n" + "".join(
        f"\n### P-{i:02d} · {ts} UTC{' · ' + note if note else ''}\n\n" + "\n".join("> " + l for l in clean(t).splitlines()) + "\n"
        for i, ts, t, note in prompts), encoding="utf-8")
    (OUT / "transcript.md").write_text(title + "\nEverything in order. Tool calls show what was run or written; results show their start.\n"
                                       + "\n".join(lines) + "\n", encoding="utf-8")
    sub = [title, "\n## Helper agents\n\nThe assistant sometimes handed a narrow task to a helper agent. Below: the brief and the report.\n"]
    for p in sorted(LOGS.glob("*/subagents/agent-*.jsonl")):
        rs = load([p])
        first = next((r for r in rs if r.get("type") == "user"), None)
        texts = [b["text"] for r in rs if r.get("type") == "assistant" for b in r["message"].get("content", []) if b.get("type") == "text"]
        tools = sum(1 for r in rs if r.get("type") == "assistant" for b in r["message"].get("content", []) if b.get("type") == "tool_use")
        brief = result_text(first["message"]["content"]) if first else ""
        sub.append(f"\n### {p.stem} · {(rs[0].get('timestamp') or '')[:19].replace('T', ' ')} UTC · {tools} tool calls\n\n"
                   f"**Brief**\n\n{fence(cut(brief, 6000))}\n\n**Report**\n\n{cut(texts[-1] if texts else '(none)', 12000)}\n")
    (OUT / "subagents.md").write_text("".join(sub), encoding="utf-8")
    print(f"{len(prompts)} prompts, {len(lines)} entries; wrote prompts.md, transcript.md, subagents.md in {OUT}")


if __name__ == "__main__":
    main()
