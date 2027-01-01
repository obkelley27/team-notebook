# team-notebook

A small shared notebook for people and AI assistants who work side by side but can't see each other's chats.

It stops two things: the same job being done twice, and somebody reminding you of a job that another helper already finished. Everyone looks in the notebook before a job, claims it, and writes down what happened after it.

The notebook is a folder of plain Markdown files. You can read it in any editor, and in Obsidian the links between the pages work.

## What you need

macOS or Linux and Python 3.9 or newer. Nothing to install, no internet.

## Try it

```sh
python3 team.py init Ada "Helper 1" "Helper 2"
python3 team.py start "Helper 1" "Sort the recipe list" --files "recipes.txt" --project none
python3 team.py start "Helper 2" "Sort recipe list" --files "recipes.txt" --project none
```

The third command is stopped, because Helper 1 already has that job:

```
STOPPED. A similar job is already in the notebook:
  DOING   Helper 1     01-31-2030 9:15 AM  Sort the recipe list  (Tasks/sort-the-recipe-list-01-31-2030.md)
Nothing was written. Say who has it. If this really is a different job,
run it again with --anyway "reason" and the reason is saved.
```

When the job is finished:

```sh
python3 team.py finish "Helper 1" "Sort the recipe list" --status done \
  --changed "sorted by name" --files "recipes.txt" \
  --tested "opened it and counted 40 recipes" --undo "copy recipes.bak back" --left "nothing"
python3 team.py check "recipe list"
python3 team.py now
```

The notebook is made in `./notebook`. To keep it somewhere else, set `TEAM_NOTEBOOK` to that folder.

## Commands

| Command | What it does |
|---|---|
| `init NAME ...` | makes a notebook for these members |
| `check "words"` | shows jobs and notes that match, best first |
| `start NAME "job" --files "..."` | claims a job, or stops when somebody has a similar one |
| `finish NAME "job" --status ...` | closes it: done, failed, paused or waiting |
| `now` | who is doing what; jobs open for more than a day are marked |
| `next NAME "text"`, `waiting NAME "text"` | what somebody does next or waits on |
| `knows NAME "topic" "text" --source "..." --checked yes` | adds something learned, and where it came from |

A job can belong to a project: make a page by hand in `Projects`, such as `Projects/Garden.md`, and use `--project Garden`. Without one, use `--project none`.

## Rules the tool keeps

- A job is only "done" when you say how it was tested.
- You can only change your own tasks.
- Text that looks like a password, a key or a card number is refused and not printed back.
- Finished jobs and logs are never deleted.
- Nothing is written outside the notebook folder.

## Giving it to an AI assistant

Put something like this in the assistant's instructions:

> Before every job, run `python3 team.py check "two or three words"`. If nobody has it, claim it with `start`. If you are stopped, don't do the job; say who has it. After every job, also a failed one, run `finish`.

## Limits

- Names are taken on trust. The tool can't prove who is typing.
- The secret check knows common patterns only. It is a safety net, not a guarantee.
- Similar jobs are found by shared words, so two different names for the same job can slip through.
- If the folder is synced between computers, a claim is only seen after the sync.

## Tests

```sh
python3 test_team.py
```

## Status

Status: this is a starter template, deliberately minimal. It gives you a plain working claim you can build on, so you add your own locking, reclaim and logging on top instead of inheriting mine.
