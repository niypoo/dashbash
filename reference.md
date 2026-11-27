# DashBash reference

## CLI

`PD` = `python3 <skill folder>/scripts/dashbash.py`, where `<skill folder>` is the base directory shown when the skill loads. Every command that changes the file validates it, saves it, and re-renders the dashboard (add `--no-render` to skip). Global options go before the command: `--file PATH` (default `<git root or cwd>/.claude/status/status.json`), `--out FILE` (default `dashboard.html` next to it).

| Command | What it does |
|---|---|
| `PD init [--project NAME] [--lang en] [--url LINK]` | Create the file, or set the project name, language or published link. |
| `PD import PLAN.md [--no-git-dates]` | Read a markdown plan. Safe to re-run: it updates what exists and adds what is new. |
| `PD phase NUMBER "Name" [--section S]` | Add a phase at the end of the execution order, or rename one. |
| `PD task "Title" --phase N [--step ...] [--id T12] [--owner claude\|user] [--status todo] [--note ...] [--at ISO]` | Add a task. Without `--id` it gets the next `T<n>`. |
| `PD set ID STATUS [--note ...] [--at ISO]` | Change a task's status (`todo`, `doing`, `blocked`, `done`). `done` stamps `done_at` with now (or `--at`); `doing` on a Claude task also sets "Working on now". |
| `PD now ["Task"] [--detail ...] [--phase N] [--agent NAME]` / `PD now --clear` | What Claude is working on. |
| `PD queue [ID ...]` / `PD queue --clear` | Set the order of Claude's next tasks for the "Up next" card (no ids: print it). The card shows 5: tasks marked `doing` first, then these ids, then the rest in plan order. Done tasks drop out by themselves. |
| `PD wait "Question" [--why ...] [--action ...] [--option A --option B] [--step ...]` / `PD wait --done "Question"` | Add (or replace) or remove something waiting on the user. `--option` adds a choice button. |
| `PD agents [--for agents\|gemini\|copilot\|cursor\|all] [--agent NAME]` | Write (or update) a DashBash section in the project's `AGENTS.md`, `GEMINI.md`, `.github/copilot-instructions.md` or `.cursor/rules/dashbash.mdc`, so any coding agent knows how to keep the plan updated. |
| `PD render` | Re-render only. |
| `PD validate` | Errors (exit 1) and warnings. |
| `PD summary [--json]` | One line (or JSON) for the chat reply: Claude's percent, phases, next phase, what is on the user, and the Up next queue. |

### Markdown import

- The deepest heading level with checkboxes under it is a **phase**; the heading level above it is a **section**. A single `#` title is the project name, not a section.
- A phase heading may carry its number: `Phase 3: Accounts`, `3. Accounts`, `المرحلة 3: الحسابات`. Otherwise phases are numbered in order.
- A task line may start with its id: `- [ ] T12 Sign in` or `- [x] **T12** Sign in`. Otherwise the id is `<phase>.<n>`.
- `[you]`, `[me]`, `[user]` or `@me` in a task line marks it as the user's task.
- A `> text` line right under a phase heading is the phase's `desc`; an indented `  > text` under a task is the task's `desc`.
- An indented bullet right under a task is its note; a trailing `· YYYY-MM-DD` on it is the task's `done_at`. This is the format Export writes, so an exported plan imports back with its notes and dates.
- `- [x]` sets `done`; its `done_at` is the date of the oldest commit that added that checked line (needs git; skip with `--no-git-dates`). Unchecking a task returns it to `todo`. Tasks marked `doing` or `blocked` in `status.json` keep that status while unchecked.

## status.json

```json
{
  "lang": "en",
  "project": "Acme Portal",
  "title": "",
  "updated": "2026-11-17T14:30:00",
  "summary": "",
  "artifact_url": "https://claude.ai/artifact/...",
  "now": { "agent": "Claude Opus 5.5", "task": "Lesson list", "detail": "Drag to reorder", "phase": 28 },
  "phases": [
    { "number": 0, "name": "Component library", "section": "Foundation" },
    { "number": 28, "name": "Provider: curriculum and lessons", "section": "Training provider", "done_at": "2026-11-10" }
  ],
  "tasks": [
    { "id": "T201", "title": "Course page shell", "phase": 28, "status": "done", "owner": "claude",
      "done_at": "2026-11-16T18:40:00", "note": "Route, layout, empty state - src/provider/course/Page.tsx" },
    { "id": "T202", "title": "Lesson list", "phase": 28, "status": "doing", "owner": "claude", "note": "Drag to reorder" },
    { "id": "T204", "title": "Approve the editor layout", "phase": 28, "status": "todo", "owner": "user", "note": "Before T205" }
  ],
  "waiting_on_user": [
    { "title": "Approve the editor layout", "why": "Needed before T205", "action": "Reply approve or send changes" }
  ],
  "ui": { "theme": "auto", "accent": "#0B6B3A", "font": "Tajawal", "size": "md" }
}
```

| Field | Rules |
|---|---|
| `agent` | Name shown for the AI agent on the page (default `Claude`). Tasks owned by `claude` or `agent` count toward its progress. |
| `lang` | `en` by default; another code only when the user asked for that language. |
| `title` | Optional. Default: "<project> plan progress" (Arabic: "تقدم خطة <project>"). |
| `summary` | Optional extra sentence. The headline (done / total / percent / next phase) is generated. |
| `phases` | Array order = execution order (drives "next phase"). The Progress tab lists phases in plan order (by `number`). `number` is the phase's number in the plan. `status` is computed from the tasks; set it only for a phase with no tasks. `total` / `done` are a last resort for a phase whose tasks cannot be found. |
| `tasks[].owner` | `claude` (or empty) counts toward progress. `user` (or a person's name) never does; open `user` tasks appear in "Tasks on you". |
| `tasks[].status` | `todo`, `doing`, `blocked`, `done`. |
| `tasks[].done_at` | `YYYY-MM-DD` or ISO time, from a real source only. Drives the Timeline tab. |
| `phases[].desc`, `tasks[].desc` | One plain-language sentence: what it does and why. Shown under the title everywhere and in exports. |
| `tasks[].steps`, `waiting_on_user[].steps` | How-to steps for the user, shown under "How to do it". Required for open user tasks. |
| `waiting_on_user[].options` | Answers the user can pick; each becomes a button. They can also write another answer. |
| `tasks[].note` | Required in practice: what was delivered, the current step, or what it involves. |
| `queue` | Optional list of task ids: the order Claude will do its next tasks in. Feeds the "Up next" card. |
| `now.phase` | The phase marked "working now" and opened by default. |
| `ui` | Default look. `theme`: `auto` / `light` / `dark`. `font`: `Tajawal`, `IBM Plex Sans Arabic`, `Cairo`, `Noto Kufi Arabic`, `Almarai`, `Inter`, `DM Sans`, `Manrope`, `Plus Jakarta Sans`, `Poppins`, `system-ui`. `size`: `sm` / `md` / `lg`. Viewers can change all of it from Settings (saved in their browser only). |

### Phase status (computed)

| Status | When |
|---|---|
| `done` | All Claude tasks done and nothing open on the user. |
| `waiting` | All Claude tasks done, but the user still has open tasks in this phase. Counts as complete for Claude. |
| `active` | Some Claude tasks done or in progress. |
| `blocked` | A Claude task is blocked and none is in progress. |
| `pending` | Nothing started. |

## Labels for other languages

English (`en`) and Arabic (`ar`) are built in. For any other `lang`, add `"labels"` to `status.json` with translations of the keys in the `EN` dictionary inside `assets/template.html` (search for `var EN = {`). Keys you leave out fall back to English. Keep `{n}`, `{d}`, `{t}`, `{p}` and `{e}` placeholders. Add `"dir": "rtl"` for a right-to-left language that is not detected automatically (ar, he, fa, ur, ps, ku, ckb, yi, dv, sd, ug are).

## The page

- Header: title, generated headline, Share (uses `artifact_url`) and Settings (theme, accent color, font, text size).
- Header buttons: Export, Share, Settings. Export gives a PDF report (cards, sections, every phase and task), an Excel workbook (Summary with progress bars, Phases, Tasks; colored statuses, filters, right-to-left sheets for Arabic), the plan as a markdown checklist that `PD import` reads back, a CSV, or the full JSON. The PDF and Excel libraries (html2pdf.js 0.10.1, ExcelJS 4.4.0 from cdnjs) load only when used.
- Four cards: Claude's completion, phases complete (and how many wait on the user), Claude tasks remaining, next phase.
- One card with the tabs as its header and a one-line hint per tab: **Progress** (sections only, collapsed, each with a bar and done / total; click a section for its phases, a phase for its tasks; tags mark the section and phase Claude is working in and what waits on the user), **Mind map** (project > sections > phases > tasks, colored by status), **Timeline** (completed work for today, 7 days, 30 days or 3 months, with a chart and a day-by-day list).
- Bottom: one full-width "Waiting on you" card listing what needs a reply and every open task owned by the user, each with its description, phase and note, and Done / Note / Problem buttons (Reply for items that need an answer). Reported items stay marked in the viewer's browser until Claude updates the plan.
- Every task, phase, section and waiting item has "Ask or comment": Question, Note or Alert, sent to Claude or posted as a comment (needs the `comments` capability; outside an artifact it copies the text for the chat).
