#!/usr/bin/env python3
"""DashBash CLI - keep a plan's status file and its dashboard in sync.

Every command that changes the status file also re-renders the dashboard,
so a live update is one command. Standard library only.

  dashbash.py init     [--project NAME] [--lang en] [--url ARTIFACT_URL] [--agent NAME]
  dashbash.py agents   [--for agents|gemini|copilot|cursor|all] [--agent NAME]   (teach any coding agent to use DashBash in this project)
  dashbash.py import   PLAN.md [--no-git-dates]
  dashbash.py phase    NUMBER "Name" [--section S] [--desc "what this phase delivers"]
  dashbash.py task     "Title" --phase N --desc "what it does" [--id T12] [--owner claude|user] [--status todo] [--note ...]
  dashbash.py set      ID STATUS [--note ...] [--desc ...] [--at ISO]   STATUS: todo|doing|blocked|done
  dashbash.py now      ["Task"] [--detail ...] [--phase N] [--agent ...] | --clear
  dashbash.py queue    [ID ...] | --clear      (what Claude works on next, in order; shown as the Up next card)
  dashbash.py wait     "Question" [--why ...] [--action ...] [--option A --option B ...] [--step ...] | --done "Question"
  dashbash.py render   [--out FILE]
  dashbash.py validate
  dashbash.py summary  [--json]

Global: --file PATH (default: <git root or cwd>/.claude/status/status.json)
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "template.html")
TASK_STATUS = ("todo", "doing", "blocked", "done")
PHASE_STATUS = ("done", "active", "blocked", "pending", "waiting")


# ---------------------------------------------------------------- basics
def project_root():
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return os.getcwd()


def now_iso():
    return dt.datetime.now().replace(microsecond=0).isoformat()


def die(msg):
    sys.stderr.write("dashbash: " + msg + "\n")
    sys.exit(1)


def load(path, create=False):
    if not os.path.exists(path):
        if not create:
            die("no status file at %s (run: dashbash.py init)" % path)
        return {"lang": "en", "project": None, "phases": [], "tasks": [],
                "waiting_on_user": [], "now": None}
    with open(path, encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            die("%s is not valid JSON: %s" % (path, e))


def save(d, path):
    d["updated"] = now_iso()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def render(d, out):
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    payload = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html.replace("__DATA__", payload))
    return os.path.abspath(out)


def same(a, b):
    return a is not None and b is not None and str(a) == str(b)


def phase_of(d, ref):
    for p in d.get("phases", []):
        if same(p.get("number"), ref) or p.get("name") == ref:
            return p
    return None


def task_of(d, tid):
    for t in d.get("tasks", []):
        if same(t.get("id"), tid):
            return t
    return None


def next_task_id(d):
    nums = [int(m.group(1)) for t in d.get("tasks", []) for m in [re.match(r"^T(\d+)$", str(t.get("id", "")))] if m]
    return "T%d" % ((max(nums) if nums else 0) + 1)


# ---------------------------------------------------------------- numbers (same rules as the page)
def mine(t):
    return not t.get("owner") or t.get("owner") in ("claude", "agent")


def stats(d):
    tasks = d.get("tasks", [])
    rows = []
    for i, p in enumerate(d.get("phases", [])):
        own = [t for t in tasks if same(t.get("phase"), p.get("number")) or (t.get("phase") is not None and t.get("phase") == p.get("name"))]
        cl = [t for t in own if mine(t)]
        tot = p.get("total", len(cl))
        dn = p.get("done", sum(1 for t in cl if t.get("status") == "done"))
        user_open = sum(1 for t in own if t.get("owner") == "user" and t.get("status") != "done")
        if own or "total" in p:
            if tot and dn >= tot:
                st = "waiting" if user_open else "done"
            elif not tot:
                st = "waiting" if user_open else p.get("status", "done")
            elif any(t.get("status") == "blocked" for t in cl) and not any(t.get("status") == "doing" for t in cl):
                st = "blocked"
            else:
                st = "active" if dn or any(t.get("status") == "doing" for t in cl) else "pending"
        else:
            st = p.get("status", "pending")
        if st in ("done", "waiting") and tot:
            dn = tot
        rows.append({"number": p.get("number"), "name": p.get("name", ""), "status": st, "total": tot, "done": dn})
    total = sum(r["total"] for r in rows)
    done = sum(r["done"] for r in rows)
    nxt = next((r for r in rows if r["status"] == "active"), None) or next((r for r in rows if r["status"] not in ("done", "waiting")), None)
    return {
        "percent": round(done * 100 / total) if total else 0,
        "claude_done": done, "claude_total": total,
        "phases_complete": sum(1 for r in rows if r["status"] in ("done", "waiting")),
        "phases_total": len(rows),
        "phases_waiting_on_user": sum(1 for r in rows if r["status"] == "waiting"),
        "tasks_on_user": sum(1 for t in tasks if t.get("owner") == "user" and t.get("status") != "done"),
        "waiting_items": len(d.get("waiting_on_user") or []),
        "next_phase": {"number": nxt["number"], "name": nxt["name"]} if nxt else None,
        "up_next": [{"id": t.get("id"), "title": t.get("title"), "status": t.get("status")} for t in queue_of(d)],
    }


QUEUE_SIZE = 5


def queue_of(d, size=QUEUE_SIZE):
    """The tasks Claude works on now and next, in order. Mirrors the page.

    1. tasks marked doing, 2. the ids in d["queue"] (the order Claude chose),
    3. then the remaining open tasks in plan order (phases array order).
    """
    tasks = d.get("tasks", [])
    open_ = [t for t in tasks if mine(t) and t.get("status") != "done"]
    def plan_key(t):
        for i, p in enumerate(d.get("phases", [])):
            if same(t.get("phase"), p.get("number")) or (t.get("phase") is not None and t.get("phase") == p.get("name")):
                return (i, tasks.index(t))
        return (len(d.get("phases", [])), tasks.index(t))
    open_.sort(key=plan_key)
    out = [t for t in open_ if t.get("status") == "doing"]
    for tid in d.get("queue") or []:
        t = next((x for x in open_ if same(x.get("id"), tid)), None)
        if t and t not in out:
            out.append(t)
    out += [t for t in open_ if t.get("status") == "todo" and t not in out]
    return out[:size]


# ---------------------------------------------------------------- validation
def validate(d):
    errs, warns = [], []
    if not isinstance(d.get("phases"), list):
        errs.append("`phases` must be a list")
        return errs, warns
    nums = [str(p.get("number")) for p in d["phases"] if p.get("number") is not None]
    for n in sorted(set(x for x in nums if nums.count(x) > 1)):
        errs.append("phase number %s is used more than once" % n)
    for i, p in enumerate(d["phases"]):
        if not p.get("name"):
            errs.append("phase #%d has no name" % (i + 1))
        if p.get("status") and p["status"] not in PHASE_STATUS:
            errs.append("phase %s: unknown status %r" % (p.get("number"), p["status"]))
    ids = [str(t.get("id")) for t in d.get("tasks", []) if t.get("id") is not None]
    for n in sorted(set(x for x in ids if ids.count(x) > 1)):
        errs.append("task id %s is used more than once" % n)
    for t in d.get("tasks", []):
        label = t.get("id") or t.get("title") or "?"
        if not t.get("title"):
            errs.append("task %s has no title" % label)
        if t.get("status", "todo") not in TASK_STATUS:
            errs.append("task %s: unknown status %r" % (label, t.get("status")))
        if t.get("phase") is None or not phase_of(d, t.get("phase")):
            errs.append("task %s: phase %r does not exist" % (label, t.get("phase")))
        if t.get("status") == "done" and not t.get("done_at"):
            warns.append("task %s is done but has no done_at (it will not show on the timeline)" % label)
        if t.get("done_at"):
            try:
                dt.datetime.fromisoformat(str(t["done_at"]))
            except ValueError:
                errs.append("task %s: done_at %r is not an ISO date" % (label, t["done_at"]))
        if not t.get("desc"):
            warns.append("task %s has no desc (what it does, in plain words)" % label)
        if not t.get("note"):
            warns.append("task %s has no note" % label)
        if t.get("owner") == "user" and t.get("status") != "done" and not t.get("steps"):
            warns.append("user task %s has no steps (how to do it)" % label)
    for p in d["phases"]:
        if not p.get("desc"):
            warns.append("phase %s (%s) has no desc" % (p.get("number"), p.get("name")))
        if "total" not in p and not any(same(t.get("phase"), p.get("number")) or t.get("phase") == p.get("name") for t in d.get("tasks", [])):
            warns.append("phase %s (%s) has no tasks listed" % (p.get("number"), p.get("name")))
    for tid in d.get("queue") or []:
        if not task_of(d, tid):
            warns.append("queue: no task with id %s" % tid)
    now = d.get("now")
    if now and now.get("phase") is not None and not phase_of(d, now["phase"]):
        errs.append("now.phase %r does not exist" % now["phase"])
    return errs, warns


# ---------------------------------------------------------------- import a markdown plan
CHECK = re.compile(r"^\s*[-*+]\s+\[( |x|X)\]\s+(.*\S)\s*$")
HEAD = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
NUM = re.compile(r"^(?:phase|stage|step|milestone|المرحلة|مرحلة)?\s*#?\s*(\d+(?:\.\d+)?)\s*[:.)\-–—]?\s*(.*)$", re.I)
TID = re.compile(r"^(?:\*\*)?([A-Z]{1,4}-?\d+(?:\.\d+)*)(?:\*\*)?\s*[:.)\-–—]?\s+(.*)$")
DESC = re.compile(r"^\s*>\s+(.*\S)\s*$")
SUB = re.compile(r"^\s{2,}[-*+]\s+(.*\S)\s*$")
DATE_TAIL = re.compile(r"^(.*?)(?:\s*·\s*)?(\d{4}-\d{2}-\d{2})$")
USER_TAG = re.compile(r"\s*(\[(?:you|me|user|انت|أنت)\]|@(?:you|me|user))\s*", re.I)


def git_done_date(path, line):
    """Date of the oldest commit that added this checked line, or None."""
    try:
        out = subprocess.run(["git", "log", "--format=%cI", "-S", line, "--", path],
                             capture_output=True, text=True, timeout=15, cwd=os.path.dirname(os.path.abspath(path)) or ".")
        dates = [x for x in out.stdout.split() if x]
        return dates[-1] if out.returncode == 0 and dates else None
    except (OSError, subprocess.SubprocessError):
        return None


def parse_plan(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    heads = [(len(m.group(1)), m.group(2), i) for i, l in enumerate(lines) for m in [HEAD.match(l)] if m]
    # the deepest heading level that has checkboxes directly under it is the phase level
    levels = {}
    cur = None
    for i, l in enumerate(lines):
        m = HEAD.match(l)
        if m:
            cur = len(m.group(1))
        elif CHECK.match(l) and cur:
            levels[cur] = levels.get(cur, 0) + 1
    phase_lvl = max(levels) if levels else None
    # sections: the nearest heading level above the phases; a lone level-1 heading is the title
    above = sorted({lv for lv, _, _ in heads if phase_lvl and lv < phase_lvl})
    if above == [1] and sum(1 for lv, _, _ in heads if lv == 1) == 1:
        above = []
    sec_lvl = above[-1] if above else None
    title = next((t for lv, t, _ in heads if lv == 1), None)
    phases, section, phase = [], "", None
    for l in lines:
        m = HEAD.match(l)
        if m:
            lv, text = len(m.group(1)), m.group(2).strip("*_ ")
            if sec_lvl and lv == sec_lvl:
                section = text
            elif phase_lvl and lv == phase_lvl:
                nm = NUM.match(text)
                num = nm.group(1) if nm and nm.group(2) else None
                name = nm.group(2) if num else text
                phase = {"number": num, "name": name, "section": section, "tasks": []}
                phases.append(phase)
            continue
        c = CHECK.match(l)
        dz = None if c else DESC.match(l)
        if dz and phase is not None:
            if phase["tasks"] and l[:1] in " \t":
                phase["tasks"][-1]["desc"] = dz.group(1).strip()
            elif not phase["tasks"]:
                phase["desc"] = dz.group(1).strip()
            continue
        sb = None if c else SUB.match(l)
        if sb and phase and phase["tasks"] and phase["tasks"][-1].get("note") is None:
            text = sb.group(1).strip()
            dm = DATE_TAIL.match(text)
            phase["tasks"][-1]["note"] = (dm.group(1).strip() if dm else text)
            phase["tasks"][-1]["date"] = dm.group(2) if dm else None
            continue
        if c:
            if phase is None:
                phase = {"number": None, "name": title or "Plan", "section": section, "tasks": []}
                phases.append(phase)
            text, owner = c.group(2), "claude"
            if USER_TAG.search(text):
                owner, text = "user", USER_TAG.sub(" ", text).strip()
            tm = TID.match(text)
            phase["tasks"].append({"id": tm.group(1) if tm else None, "title": (tm.group(2) if tm else text).strip(),
                                   "done": c.group(1) in "xX", "owner": owner, "line": l.strip(), "note": None, "date": None, "desc": None})
    # numbers: keep the plan's own, fill the rest in order
    used = {p["number"] for p in phases if p["number"] is not None}
    n = 0
    for p in phases:
        if p["number"] is None:
            n += 1
            while str(n) in used:
                n += 1
            p["number"] = str(n)
        if re.fullmatch(r"\d+", str(p["number"])):
            p["number"] = int(p["number"])
    return title, phases


def cmd_import(d, a):
    title, phases = parse_plan(a.plan)
    if not phases:
        die("no headings with checklists (- [ ] / - [x]) found in %s" % a.plan)
    if title and not d.get("project"):
        d["project"] = title
    use_git = not a.no_git_dates
    added_p = added_t = updated = 0
    for p in phases:
        ex = phase_of(d, p["number"]) or phase_of(d, p["name"])
        if not ex:
            ex = {"number": p["number"], "name": p["name"], "section": p["section"]}
            d.setdefault("phases", []).append(ex)
            added_p += 1
        else:
            ex["name"] = p["name"]
            if p["section"]:
                ex["section"] = p["section"]
        if p.get("desc") and not ex.get("desc"):
            ex["desc"] = p["desc"]
        for k, t in enumerate(p["tasks"], 1):
            tid = t["id"] or "%s.%d" % (ex["number"], k)
            cur = task_of(d, tid) or next((x for x in d.get("tasks", []) if same(x.get("phase"), ex["number"]) and x.get("title") == t["title"]), None)
            if not cur:
                cur = {"id": tid, "title": t["title"], "phase": ex["number"], "owner": t["owner"], "status": "todo", "note": ""}
                d.setdefault("tasks", []).append(cur)
                added_t += 1
            else:
                cur["title"] = t["title"]
                updated += 1
            if t.get("desc") and not cur.get("desc"):
                cur["desc"] = t["desc"]
            if t.get("note") and not cur.get("note"):
                cur["note"] = t["note"]
            if t["done"]:
                cur["status"] = "done"
                if not cur.get("done_at") and t.get("date"):
                    cur["done_at"] = t["date"]
                if not cur.get("done_at") and use_git:
                    when = git_done_date(a.plan, t["line"])
                    if when:
                        cur["done_at"] = when
            elif cur.get("status") == "done":
                cur["status"] = "todo"
                cur.pop("done_at", None)
            if t["owner"] == "user":
                cur["owner"] = "user"
    return "imported %d phases, %d tasks (%d new phases, %d new tasks, %d updated)" % (
        len(phases), sum(len(p["tasks"]) for p in phases), added_p, added_t, updated)


# ---------------------------------------------------------------- commands
def cmd_init(d, a):
    if a.project:
        d["project"] = a.project
    if a.lang:
        d["lang"] = a.lang
    if a.url:
        d["artifact_url"] = a.url
    if a.agent:
        d["agent"] = a.agent
    return "status file ready"


AGENT_TARGETS = {
    "agents": "AGENTS.md",                       # Codex, Cursor, Jules, Amp, Aider (via config), many others
    "gemini": "GEMINI.md",                       # Gemini CLI
    "copilot": ".github/copilot-instructions.md",  # GitHub Copilot
    "cursor": ".cursor/rules/dashbash.mdc",      # Cursor project rules
}
BLOCK_START, BLOCK_END = "<!-- dashbash:start -->", "<!-- dashbash:end -->"


def agent_block(cli, name):
    return """%s
## Plan dashboard (DashBash)

This project tracks its plan with DashBash: a status file (`.claude/status/status.json`) and a dashboard page (`.claude/status/dashboard.html`) kept in sync by one CLI. Below, `PD` means:

    python3 %s

**When the user asks for status, progress, a dashboard, "where are we" or "what's left"** (in any language):
1. If the status file is missing, build it: `PD import PLAN.md` for a markdown checklist plan, otherwise `PD init --project "Name" --agent "%s"` then `PD phase N "Name" --section S --desc "..."` and `PD task "Title" --phase N --desc "..."` for each phase and task.
2. `PD validate` and fix every error. Then open `.claude/status/dashboard.html` for the user and reply in at most 4 lines based on `PD summary`.

**After you finish any piece of work, for the rest of the conversation:** record it before ending your turn - `PD set T12 done --note "what was delivered"`, `PD set T13 doing`, `PD task "New task" --phase 4 --desc "..."`, `PD queue T13 T15 ...` if the next tasks will not follow plan order, `PD now --clear` when idle - then say one line such as "Dashboard updated: 62%%".

**Rules**
- Never invent tasks, dates or progress. `done_at` comes from a real commit date or the moment the task finishes.
- Progress counts the agent's tasks only (owner `claude`/`agent`). Work only the user can do gets `--owner user`, a `--desc`, and a `--step` for each concrete step.
- Every phase and task gets `--desc`: one plain sentence on what it does and why.
- Questions for the user: `PD wait "Question?" --why "..." --option "Choice A" --option "Choice B"`, and ask in chat too. Remove it with `PD wait --done "Question?"` once answered.
- The dashboard is English unless the user asked for another language (`PD init --lang ar`).
- Messages the user pastes from the page start with `[Done]`, `[Note]`, `[Problem]`, `[Question]`, `[Alert]` or `[Answer]` and name the task: act on them and update the plan with the CLI.

Full reference: %s
%s
""" % (BLOCK_START, cli, name or "Agent", os.path.join(os.path.dirname(HERE), "reference.md"), BLOCK_END)


def cmd_agents(a, root):
    targets = list(AGENT_TARGETS) if a.target == "all" else [a.target]
    cli = os.path.join(HERE, "dashbash.py")
    out = []
    for t in targets:
        path = os.path.join(root, AGENT_TARGETS[t])
        block = agent_block(cli, a.agent)
        if t == "cursor":
            block = "---\ndescription: DashBash plan dashboard - status, progress, keeping the plan updated\nalwaysApply: true\n---\n" + block
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if t == "cursor":
            new = block
        elif BLOCK_START in old and BLOCK_END in old:
            new = old[:old.index(BLOCK_START)] + block.strip("\n") + old[old.index(BLOCK_END) + len(BLOCK_END):]
        else:
            new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + block
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
        out.append(("updated " if old else "created ") + os.path.relpath(path, root))
    return out


def cmd_phase(d, a):
    num = int(a.number) if re.fullmatch(r"\d+", a.number) else a.number
    p = phase_of(d, num)
    if p:
        p["name"] = a.name
        if a.section is not None:
            p["section"] = a.section
        if a.desc is not None:
            p["desc"] = a.desc
        return "updated phase %s" % num
    d.setdefault("phases", []).append({"number": num, "name": a.name, "section": a.section or "", "desc": a.desc or ""})
    return "added phase %s" % num


def cmd_task(d, a):
    p = phase_of(d, int(a.phase) if re.fullmatch(r"\d+", a.phase) else a.phase)
    if not p:
        die("phase %s does not exist (add it with: dashbash.py phase %s \"Name\")" % (a.phase, a.phase))
    tid = a.id or next_task_id(d)
    if task_of(d, tid):
        die("task %s already exists (use: dashbash.py set %s STATUS)" % (tid, tid))
    t = {"id": tid, "title": a.title, "desc": a.desc or "", "phase": p["number"], "status": a.status, "owner": a.owner, "note": a.note or ""}
    if a.step:
        t["steps"] = a.step
    if a.status == "done":
        t["done_at"] = a.at or now_iso()
    d.setdefault("tasks", []).append(t)
    return "added task %s" % tid


def cmd_set(d, a):
    t = task_of(d, a.id)
    if not t:
        die("no task with id %s" % a.id)
    t["status"] = a.status
    if a.note is not None:
        t["note"] = a.note
    if a.desc is not None:
        t["desc"] = a.desc
    if a.step:
        t["steps"] = a.step
    if a.status == "done":
        t["done_at"] = a.at or t.get("done_at") or now_iso()
        if d.get("queue"):
            d["queue"] = [q for q in d["queue"] if not same(q, t.get("id"))]
        now = d.get("now") or {}
        if now.get("task") in (t.get("title"), t.get("id")):
            d["now"] = None
    else:
        t.pop("done_at", None)
        if a.status == "doing" and t.get("owner", "claude") == "claude":
            prev = d.get("now") or {}
            d["now"] = {"agent": prev.get("agent", "Claude"), "task": t["title"], "detail": t.get("note", ""), "phase": t["phase"]}
    return "%s -> %s" % (a.id, a.status)


def cmd_now(d, a):
    if a.clear:
        d["now"] = None
        return "now cleared"
    if not a.task:
        die("give a task title or --clear")
    prev = d.get("now") or {}
    d["now"] = {"agent": a.agent or prev.get("agent", "Claude"), "task": a.task, "detail": a.detail or "",
                "phase": (int(a.phase) if a.phase and re.fullmatch(r"\d+", a.phase) else a.phase)}
    return "now: %s" % a.task


def cmd_queue(d, a):
    if a.clear:
        d.pop("queue", None)
        return "queue cleared (plan order)"
    if not a.ids:
        return "up next: " + (" > ".join("%s %s" % (t.get("id", ""), t.get("title", "")) for t in queue_of(d)) or "nothing")
    for tid in a.ids:
        t = task_of(d, tid)
        if not t:
            die("no task with id %s" % tid)
        if not mine(t):
            die("task %s is on the user; the queue is for Claude's tasks" % tid)
    d["queue"] = list(a.ids)
    return "up next: " + " > ".join("%s %s" % (t.get("id", ""), t.get("title", "")) for t in queue_of(d))


def cmd_wait(d, a):
    items = d.setdefault("waiting_on_user", [])
    if a.done:
        before = len(items)
        d["waiting_on_user"] = [w for w in items if w.get("title") != a.done]
        return "removed %d waiting item(s)" % (before - len(d["waiting_on_user"]))
    if not a.title:
        die("give a title or --done TITLE")
    item = {"title": a.title, "why": a.why or "", "action": a.action or ""}
    if a.option:
        item["options"] = a.option
    if a.step:
        item["steps"] = a.step
    items[:] = [w for w in items if w.get("title") != a.title] + [item]
    return "waiting on user: %s" % a.title


def main():
    root = project_root()
    ap = argparse.ArgumentParser(prog="dashbash.py", description=__doc__.split("\n")[0])
    ap.add_argument("--file", default=os.path.join(root, ".claude", "status", "status.json"))
    ap.add_argument("--out", default=None, help="dashboard HTML (default: next to the status file)")
    ap.add_argument("--no-render", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init"); s.add_argument("--project"); s.add_argument("--lang"); s.add_argument("--url", help="published dashboard link")
    s.add_argument("--agent", help="name shown for the AI agent on the page (default Claude)")
    s = sub.add_parser("agents"); s.add_argument("--for", dest="target", default="agents", choices=list(AGENT_TARGETS) + ["all"])
    s.add_argument("--agent", help="the agent's name, e.g. Codex or Gemini")
    s = sub.add_parser("import"); s.add_argument("plan"); s.add_argument("--no-git-dates", action="store_true")
    s = sub.add_parser("phase"); s.add_argument("number"); s.add_argument("name"); s.add_argument("--section"); s.add_argument("--desc")
    s = sub.add_parser("task"); s.add_argument("title"); s.add_argument("--phase", required=True); s.add_argument("--id")
    s.add_argument("--owner", default="claude"); s.add_argument("--status", default="todo", choices=TASK_STATUS)
    s.add_argument("--note"); s.add_argument("--at"); s.add_argument("--desc"); s.add_argument("--step", action="append", help="a how-to step (repeat)")
    s = sub.add_parser("set"); s.add_argument("id"); s.add_argument("status", choices=TASK_STATUS); s.add_argument("--note"); s.add_argument("--desc"); s.add_argument("--at")
    s.add_argument("--step", action="append", help="replace the how-to steps (repeat)")
    s = sub.add_parser("now"); s.add_argument("task", nargs="?"); s.add_argument("--detail"); s.add_argument("--phase"); s.add_argument("--agent"); s.add_argument("--clear", action="store_true")
    s = sub.add_parser("wait"); s.add_argument("title", nargs="?"); s.add_argument("--why"); s.add_argument("--action"); s.add_argument("--done")
    s.add_argument("--option", action="append", help="an answer the user can pick (repeat)"); s.add_argument("--step", action="append")
    s = sub.add_parser("queue"); s.add_argument("ids", nargs="*", help="task ids in the order Claude will do them"); s.add_argument("--clear", action="store_true")
    sub.add_parser("render")
    sub.add_parser("validate")
    s = sub.add_parser("summary"); s.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.cmd == "agents":
        for line in cmd_agents(a, root):
            print(line)
        return
    path = os.path.abspath(a.file)
    out = os.path.abspath(a.out) if a.out else os.path.join(os.path.dirname(path), "dashboard.html")
    d = load(path, create=a.cmd in ("init", "import"))

    if a.cmd == "validate":
        errs, warns = validate(d)
        for e in errs:
            print("error:   " + e)
        for w in warns:
            print("warning: " + w)
        print("ok" if not errs else "%d error(s)" % len(errs))
        sys.exit(1 if errs else 0)
    if a.cmd == "summary":
        s = stats(d)
        if a.json:
            print(json.dumps(s, ensure_ascii=False))
        else:
            nx = s["next_phase"]
            print(("%d%% of " + (d.get("agent") or "Claude").replace("%", "%%") + "'s tasks (%d/%d) · phases %d/%d · next: %s · on you: %d task(s), %d waiting item(s)") % (
                s["percent"], s["claude_done"], s["claude_total"], s["phases_complete"], s["phases_total"],
                ("%s %s" % (nx["number"], nx["name"])) if nx else "none", s["tasks_on_user"], s["waiting_items"]))
            if s["up_next"]:
                print("up next: " + " > ".join("%s %s" % (t["id"] or "", t["title"]) for t in s["up_next"]))
        return
    if a.cmd == "render":
        print(render(d, out))
        return

    msg = {"init": cmd_init, "import": cmd_import, "phase": cmd_phase, "task": cmd_task,
           "set": cmd_set, "now": cmd_now, "wait": cmd_wait, "queue": cmd_queue}[a.cmd](d, a)
    if not d.get("project"):
        d["project"] = os.path.basename(root)
    errs, _ = validate(d)
    save(d, path)
    print(msg)
    for e in errs:
        print("error:   " + e)
    if not a.no_render:
        print(render(d, out))


if __name__ == "__main__":
    main()
