# The clara_* tools

Every tool takes `actor` besides the fields below: Your name as an agent: "claude" or "agent:claude". Usually left out: Clara takes it from CLARA_ACTOR or from your client, and then refuses any other name. It always means an agent, never a person, and a connection keeps the name its first call used.

A refusal comes back as a tool error whose text starts with its code, such as `CLAIM_DEPENDENCY:`, and says what to do next. No tool deletes a ticket, a comment or an event; `clara_update` and `clara_checkpoint` write over the text they are given.

## clara_project

Start here. The project in short: what it is for, how much work is in each status, the active sprint, the work you hold, and how many tickets are ready for you.

Reads only: annotated `readOnlyHint`.

It takes nothing but `actor`.

Runs `project.show`, `idea.get`, `ticket.list`, `ticket.next`.

## clara_next

The best ready ticket for you: in todo, every dependency done, free or already yours; the active sprint first, then priority, then rank. It does not claim it.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `limit` | whole number from 1 to 50 |  | How many tickets to suggest, best first. Default 1. |

Runs `ticket.next`.

## clara_list

Tickets that match a query, one line each: `status:todo label:auth`, `is:ready`, `is:mine`, `epic:GEN-4 sort:-priority`. Without a query, every live ticket by priority and rank. The query language is in docs/QUERY.md.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `query` | string |  | A query, such as status:todo assignee:me. See docs/QUERY.md. |
| `archived` | true or false |  | Look at archived tickets too. Default `false`. |

Runs `ticket.list`.

## clara_get

One ticket, live or archived, with what it waits for, what waits for it, its acceptance criteria, the commits and branches `clara sync` linked to it and, for an epic, its progress.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |

Runs `ticket.get`.

## clara_context

Everything worth reading before starting a ticket, within a size budget: its acceptance criteria, the handoff note, open review notes, answered questions, what each dependency delivered and which files it changed, the epic, the playbooks and decisions people accepted that bear on it, the conventions, the opening of the idea, recent comments and the checks. Read it before you write code.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `budget` | whole number from 2000 to 200000 |  | How much board text to gather, in characters (about four to a token). Default 16000. |

Runs `ticket.context`.

## clara_create

Adds a ticket with the next free id. Use it for extra work you find, instead of quietly doing it. Agents create in the backlog, where a person decides when it is ready. Write acceptance criteria that can be checked.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `title` | string, up to 200 characters | yes | One line saying what the work is. |
| `template` | string |  | A ticket template in .clara/templates, by name, such as bug. The ticket starts with its type, priority, points, labels, epic, release and body; what is given here wins, and labels and criteria are added to its own. |
| `type` | one of `epic`, `story`, `task`, `bug`, `chore`, `spike` |  | epic, story, task, bug, chore or spike. Default: the template's type, or task. |
| `priority` | one of `p0`, `p1`, `p2`, `p3` |  | p0 is the most urgent, p3 the least. Default: the template's priority, or p2. |
| `status` | one of `backlog`, `todo` |  | Where the ticket starts: backlog or todo. |
| `points` | number from 0 to 1000 |  | An estimate of size. |
| `assignee` | string |  | A person by name, or an agent as agent:&lt;name>. |
| `labels` | list of strings; up to 50 |  | Labels, such as auth or billing. |
| `epic` | string, up to 40 characters |  | The epic this belongs to. |
| `parent` | string, up to 40 characters |  | The ticket this is a part of. |
| `sprint` | string, up to 12 characters |  | The sprint: 3 or S3. |
| `release` | string |  | The release, such as v0.3.0. |
| `depends_on` | list of strings, up to 40 characters; up to 100 |  | Tickets that must be done first. |
| `due` | string |  | The due date, YYYY-MM-DD. |
| `description` | string, up to 100000 characters |  | What the work is and why, in Markdown. With a template, it replaces the template's opening text and keeps its sections. |
| `criteria` | list of strings, up to 500 characters; up to 100 |  | Acceptance criteria, one sentence each. |

Runs `ticket.create`.

## clara_update

Changes the fields given and leaves the rest. `null` clears a field. Claiming, blocking and completing have their own tools, so the log says what happened in words. You rewrite the body only of a ticket you hold, and keep its acceptance criteria and handoff note as they are; you name a branch or pull request only on a ticket you hold and have not handed in.

Changes the board and writes over the value of each field it is given: annotated `destructiveHint`. It deletes no ticket, comment or event.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `title` | string, up to 200 characters |  | A new title. |
| `type` | one of `epic`, `story`, `task`, `bug`, `chore`, `spike` |  | epic, story, task, bug, chore or spike. |
| `priority` | one of `p0`, `p1`, `p2`, `p3` |  | p0 is the most urgent, p3 the least. |
| `points` | number from 0 to 1000, or `null` |  | An estimate of size. |
| `labels` | list of strings; up to 50 |  | Replace every label with these. |
| `add_labels` | list of strings; up to 50 |  | Labels to add. |
| `remove_labels` | list of strings; up to 50 |  | Labels to remove. |
| `epic` | string, up to 40 characters, or `null` |  | The epic this belongs to. |
| `parent` | string, up to 40 characters, or `null` |  | The ticket this is a part of. |
| `sprint` | string, up to 12 characters, or `null` |  | The sprint: 3 or S3. |
| `release` | string, or `null` |  | The release, such as v0.3.0. |
| `due` | string, or `null` |  | The due date, YYYY-MM-DD. |
| `branch` | string, or `null` |  | The git branch with the work. |
| `pr` | string, or `null` |  | The pull request: a number or a URL. |
| `body` | string, up to 100000 characters |  | The whole Markdown body of the ticket, replacing what is there. |
| `base` | string, up to 100000 characters |  | The body the edit started from. When the body is no longer this, nothing is saved. |

Runs `ticket.update`.

## clara_claim

Takes a ticket and starts it in one step: sets you as the assignee and moves it to in_progress. Refused when someone else holds it, a dependency is not done, a WIP limit is reached, or (for agents) it is still in the backlog. Of two claims at the same moment, exactly one succeeds.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |

Runs `ticket.claim`.

## clara_release

Gives a ticket back so someone else can claim it: clears the assignee and, if it was started, returns it to todo. Say why in the note, and checkpoint first so the next holder can carry on.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `note` | string, up to 4000 characters |  | Why you let it go, for whoever picks it up. |

Runs `ticket.release`.

## clara_checkpoint

Rewrites the ticket's Handoff section so a fresh session, or someone else, can carry on: what is done, what is next, what to watch out for. Can tick acceptance criteria by number, starting at 1.

Changes the board and writes over the handoff note, with the one it is given: annotated `destructiveHint`. It deletes no ticket, comment or event.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `handoff` | string, up to 20000 characters |  | Where the work stands, for whoever picks it up next. |
| `done` | list of whole number from 1 to 1000; up to 100 |  | Numbers of the acceptance criteria that are now met. |
| `undone` | list of whole number from 1 to 1000; up to 100 |  | Numbers of the acceptance criteria that are no longer met. |

Runs `ticket.checkpoint`.

## clara_block

Stops work on a ticket you hold until a person answers one question. Use it whenever you are stuck or a decision is needed: never guess. Ask one clear question that can be answered in a sentence.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `reason` | string, up to 4000 characters | yes | What is in the way. |
| `question` | string, up to 4000 characters | yes | The question a person must answer before the work can go on. |

Runs `ticket.block`.

## clara_comment

Adds a comment to the ticket's timeline. Mentioning @name puts the ticket in that person's "needs you" list until they act on it.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `text` | string, up to 20000 characters | yes | The comment, in Markdown. Mention people with @name. |

Runs `ticket.comment`.

## clara_complete

Hands in a ticket you hold: a summary of what changed and how it was tested, and the commit, branch or pull request. It moves to review; never mark your own work done. When the board has checks, run `clara verify <id>` in the repository on the commit you hand in, and pass that commit: completing is refused until every check has passed on it.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `summary` | string, up to 20000 characters | yes | What was done, in a sentence or two, for the reviewer. |
| `commit` | string |  | The commit with the work. |
| `branch` | string |  | The git branch with the work. |
| `pr` | string |  | The pull request: a number or a URL. |

Runs `ticket.complete`.

## clara_review

Approves a ticket in review, or sends it back with notes on what to change. Whether an agent may review depends on the board: only in `agent` review mode, only as the named reviewer, and never its own work.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 40 characters | yes | The ticket: 12, gen-12 or GEN-12. |
| `verdict` | one of `approve`, `request_changes` | yes | approve moves the work to done; request_changes sends it back to its holder. |
| `note` | string, up to 4000 characters |  | For request_changes, what must change, so the next attempt gets it right. For approve, a note for the log. |

Runs `ticket.approve`, `ticket.request_changes`.

## clara_knowledge_propose

Proposes a short note for this project, as a draft a person accepts or rejects: a playbook, how to do something here that you had to work out, or a decision, a choice made and why. Propose one when you learned something the next agent would otherwise have to learn again; not for what the code or its comments already say. Name the tickets, labels and paths it is about, so it reaches the agents whose work it bears on.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `kind` | one of `playbook`, `decision` | yes | playbook: how to do something in this project. decision: a choice that was made, and why. |
| `title` | string, up to 200 characters | yes | One line saying what the note is about. |
| `body` | string, up to 20000 characters | yes | The note, in Markdown. Short and specific: what to do or what was decided, and why. |
| `name` | string |  | The file name without .md: letters, digits, dots, dashes and underscores. Default: made from the title. |
| `labels` | list of strings; up to 20 |  | Labels it bears on: tickets with one of them get the note in their context. |
| `tickets` | list of strings, up to 40 characters; up to 50 |  | Tickets and epics it is about, and the work under them: 12, gen-12 or GEN-12. |
| `files` | list of strings, up to 200 characters; up to 50 |  | Paths in the repository it is about: a file, a folder ending in /, or a pattern with * and **, such as src/**/*.test.ts. |

Runs `knowledge.propose`.

## clara_plan_propose

Proposes a plan for this project, for a person to review, edit and apply: epics, and stories with acceptance criteria, sizes, labels and dependencies, a suggested sprint split, risks and open questions. Nothing reaches the board until a person applies it, in one commit. Read the idea (`clara://idea`) and the tickets already there first, and plan only what is not on the board; with the idea partly built, also give changes to tickets there and the tickets it no longer needs. Give each new epic and story a short ref of your own (E1, S1) so stories can name their epic and what they wait for. Keep stories to one working session, 1 to 5 points. A plan with a problem is refused with every problem listed: fix them all and propose it again.

Changes the board; deletes nothing.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `summary` | string, up to 2000 characters | yes | A paragraph: what the plan builds, and in what order. |
| `epics` | list of object; up to 20 |  | New epics: each with a ref of your own (E1), a title, a description and labels. |
| `stories` | list of object; up to 150 |  | New stories: each with a ref (S1), a title starting with a verb, a description, acceptance criteria, points, priority, labels, its epic, what it depends on and its sprint. |
| `sprints` | list of object; up to 12 |  | The suggested sprints, in order, each with a name and a goal; a story names one by its number, from 1. |
| `changes` | list of object; up to 100 |  | Changes to tickets on the board: a new title or description, criteria and labels to add, new points, and why. |
| `obsolete` | list of object; up to 100 |  | Tickets on the board the idea no longer needs, each with why. |
| `risks` | list of strings, up to 1000 characters; up to 30 |  | What could go wrong, one sentence each. |
| `questions` | list of strings, up to 1000 characters; up to 30 |  | What a person must decide, one question each. |

Runs `plan.propose`.

## clara_sprint

A sprint and its tickets in board order. Without an id, the active sprint.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `id` | string, up to 12 characters |  | The sprint: 3 or S3. Default: the active sprint. |

Runs `sprint.show`.

## clara_standup

What was finished in a recent span of time, newest first, and what is waiting for review, in progress or blocked now. In-progress tickets with no news for a while are listed as stale.

Reads only: annotated `readOnlyHint`.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `since` | string |  | How far back to look for finished work: 90m, 24h, 3d or 1w. Default 24h. |

Runs `project.standup`.

In a run Clara started (`clara start`, `clara work`), the server also offers `clara_permission`: the approval bridge, which your agent CLI calls when its rules do not decide whether you may use a tool. You need not call it yourself.

## clara_permission

Asks a person whether this run may use a tool its rules do not allow, and waits for the answer: up to ten minutes, then it is denied. Your agent CLI calls this for you when it needs to; calling it yourself only asks the same question.

Leaves the board as it is: the question and its answer are kept with the run, on the machine running it.

| Field | Takes | Needed | What it is |
| --- | --- | --- | --- |
| `tool_name` | string, up to 200 characters | yes | The tool the agent wants to use, such as Bash or WebFetch. |
| `input` | object |  | What the agent wants to do with the tool: its arguments. |
| `tool_use_id` | string, up to 200 characters |  | The id the agent gave this use of the tool. |

Runs `run.ask`.
