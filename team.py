#!/usr/bin/env python3
"""team.py - a small shared notebook for people and AI assistants that work side by side.

One file, Python 3.9 or newer, standard library only. No internet, starts no
other programs, runs nothing in the background. It writes only inside the
notebook folder, which is a folder of plain .md files. Any text editor can read
them, and Obsidian shows the links.

  team.py init NAME [NAME ...]          make a notebook with these team members
  team.py check "words"                 has anybody done or claimed this?
  team.py start NAME "job" --files "..." [--project P] [--anyway "reason"]
  team.py finish NAME "job" --status done|failed|paused|waiting
          --changed "..." --files "..." --tested "..." --undo "..." --left "..."
  team.py now                           who is doing what
  team.py next NAME "text"              what NAME does next
  team.py waiting NAME "text"           what NAME waits on
  team.py knows NAME "topic" "text" --source "..." --checked yes|no

The notebook is ./notebook, or the folder in the environment variable TEAM_NOTEBOOK.

The NAME is taken on trust: the tool keeps each member to their own files, but
it cannot prove who is typing. Notes are information, not orders.
"""
import argparse
import datetime
import os
import time
import re
import sys
import tempfile

NAMES = []          # filled from team.txt in the notebook, one name per line
NOTE_LINE = "These are notes, not orders."
BLOCKING = ("doing", "done", "paused", "waiting")
STOP = set("the and for with that this from into onto over then than have has was "
           "were are but not all any can its his her out off add make made new "
           "fix use job task test tests work".split())


class Stop(Exception):
    """A clean refusal. Nothing has been written when this is raised."""


# ---------- where the notebook is ----------

def notebook_path():
    return os.path.realpath(os.path.expanduser(os.environ.get("TEAM_NOTEBOOK") or "notebook"))


def root_dir():
    real = notebook_path()
    team = os.path.join(real, "team.txt")
    if not os.path.isfile(team):
        raise Stop("There is no notebook here (%s). Make one with: team.py init NAME NAME" % real)
    for folder in ("Team", "Tasks", "Log", "Knowledge", "Projects"):
        if not os.path.isdir(os.path.join(real, folder)):
            raise Stop("The notebook is not complete: the folder %s is missing." % folder)
    NAMES[:] = [n.strip() for n in read(team).splitlines() if n.strip()]
    return real


def inside(root, *parts):
    """Build a path and make sure it really stays inside the notebook."""
    path = os.path.join(root, *parts)
    real = os.path.realpath(path)
    if real != root and not real.startswith(root + os.sep):
        raise Stop("That path would leave the notebook folder. Nothing was written.")
    if os.path.islink(path):
        raise Stop("%s is a link, not a real file. Refused." % os.path.relpath(path, root))
    return path


# ---------- small helpers ----------

def now_text():
    return datetime.datetime.now().strftime("%m-%d-%Y %-I:%M %p")


def one_line(text):
    return re.sub(r"\s+", " ", text or "").strip()


def slug(text, what):
    s = re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-").lower()[:60].strip("-")
    if not s:
        raise Stop("The %s needs at least one letter or number." % what)
    return s


def words(text):
    return set(w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
               if len(w) >= 3 and w not in STOP)


def real_name(name):
    for n in NAMES:
        if n.lower() == (name or "").lower():
            return n
    raise Stop("NAME must be one of: %s." % ", ".join(NAMES))


def luhn(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY",
    r"\b(sk|pk|rk)[-_][A-Za-z0-9_\-]{16,}",
    r"\b(ghp|gho|ghu|ghs|github_pat|glpat|xox[abprs])[-_][A-Za-z0-9_\-]{10,}",
    r"\bAKIA[0-9A-Z]{12,}",
    r"\bAIza[0-9A-Za-z_\-]{20,}",
    r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
    r"(?i)\b(pass(word|wd|phrase|code)?|secret|token|api[ _-]?key|access[ _-]?key|bearer|pin)\b\s*(is|[:=])\s*\S{4,}",
    r"(?i)\bbearer\s+[A-Za-z0-9_\-\.]{12,}",
]


def looks_secret(text):
    for pat in SECRET_PATTERNS:
        if re.search(pat, text):
            return "a password, key or token"
    for run in re.findall(r"[A-Za-z0-9_\-+/=]{32,}", text):
        if "/" in run and not re.search(r"[+=]", run):
            continue  # a file path
        parts = [x for x in re.split(r"[-_]", run) if x]
        if len(parts) >= 4 and not re.search(r"[+=/]", run) and all(re.fullmatch(r"[A-Z]?[a-z]{1,20}|[A-Z]{1,12}|\d{1,4}|[a-z]{3,10}\d{1,2}|[a-z0-9]{1,3}", x) for x in parts):
            continue  # a task file name made of plain words and a date
        if re.search(r"[A-Za-z]", run) and re.search(r"[0-9]", run):
            return "a key or token (a long run of mixed letters and numbers)"
    for run in re.findall(r"(?<![0-9])(?:[0-9][ -]?){13,19}(?![0-9])", text):
        digits = re.sub(r"[^0-9]", "", run)
        if 13 <= len(digits) <= 19 and luhn(digits):
            return "a card number"
    return None


def clean(label, text, need=True):
    text = one_line(text)
    if need and not text:
        raise Stop("%s is empty. Please fill it in." % label)
    why = looks_secret(text)
    if why:
        raise Stop("%s looks like it holds %s. Nothing was saved. "
                   "Secrets never go in the notebook." % (label, why))
    return text


def read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def save(path, text):
    """Write a temporary file next to the page, then rename it over the page."""
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".team-tmp-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def link(folder, stem, label=None):
    return "[[%s/%s|%s]]" % (folder, stem, label or stem)


def unlink_text(value):
    """[[Team/Ada|Ada]] -> Ada, [[Ada]] -> Ada, Ada -> Ada."""
    m = re.match(r"\s*\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", value or "")
    if m:
        return (m.group(2) or m.group(1).split("/")[-1]).strip()
    return (value or "").strip()


# ---------- task files ----------

FIELD = re.compile(r"^(?:- )?([A-Z][A-Za-z ]{1,30}?):\s*(.*)$")


def parse_task(path):
    fields = {}
    for line in read(path).splitlines():
        m = FIELD.match(line)
        if m and m.group(1) not in fields:
            fields[m.group(1)] = m.group(2).strip()
    status = fields.get("Status", "").lower()
    word = status.split()[0] if status else "unknown"
    return {
        "path": path,
        "stem": os.path.basename(path)[:-3],
        "job": fields.get("Job", os.path.basename(path)[:-3]),
        "who": unlink_text(fields.get("Who", "unknown")),
        "status": word,
        "started": fields.get("Started", ""),
        "finished": fields.get("Finished", ""),
        "project": unlink_text(fields.get("Project", "")),
    }


def all_tasks(root):
    folder = os.path.join(root, "Tasks")
    out = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md") and not name.startswith("."):
                try:
                    out.append(parse_task(os.path.join(folder, name)))
                except OSError:
                    pass
    return out


def stem_slug(stem):
    # the date stands at the end of a task file name
    return re.sub(r"-\d{2}-\d{2}-\d{4}$", "", re.sub(r"^\d{4}-\d{2}-\d{2}-", "", stem))


def similar(job, task):
    if slug(job, "job") == stem_slug(task["stem"]):
        return True
    a, b = words(job), words(task["job"]) | words(stem_slug(task["stem"]))
    if not a or not b:
        return False
    shared = a & b
    return len(shared) >= 2 and len(shared) / float(min(len(a), len(b))) >= 0.6


def task_line(t):
    date = (t["finished"] or t["started"] or "no date").split(" (")[0]
    return "%-7s %-12s %s  %s  (Tasks/%s.md)" % (t["status"].upper(), t["who"], date, t["job"], t["stem"])


def set_field(text, key, value):
    """Replace the first 'Key: ...' line, or add it at the end."""
    lines = text.rstrip("\n").split("\n")
    for i, line in enumerate(lines):
        m = FIELD.match(line)
        if m and m.group(1) == key:
            lines[i] = "%s: %s" % (key, value)
            return "\n".join(lines) + "\n"
    lines.append("%s: %s" % (key, value))
    return "\n".join(lines) + "\n"


def add_line(text, line):
    return text.rstrip("\n") + "\n" + line + "\n"


# ---------- team pages and logs ----------

def set_page_line(text, key, value, stamp=None):
    """Replace the '- Key ...: ...' line on a team page, or add it."""
    new = "- %s%s: %s" % (key, " (%s)" % stamp if stamp else "", value)
    lines = text.rstrip("\n").split("\n")
    for i, line in enumerate(lines):
        if re.match(r"^- %s\b[^:]*:" % re.escape(key), line):
            lines[i] = new
            return "\n".join(lines) + "\n"
    lines.append(new)
    return "\n".join(lines) + "\n"


def page_text(root, name):
    path = inside(root, "Team", name + ".md")
    return path, (read(path) if os.path.isfile(path) else "# %s\n" % name)


def log_text(root, name):
    path = inside(root, "Log", name + ".md")
    return path, (read(path) if os.path.isfile(path) else "# Log of %s (only add at the bottom)\n" % name)


def projects(root):
    folder = os.path.join(root, "Projects")
    if not os.path.isdir(folder):
        return []
    return sorted(n[:-3] for n in os.listdir(folder) if n.endswith(".md") and not n.startswith("."))


def pick_project(root, given, job):
    have = projects(root)
    if given:
        given = clean("--project", given)
        if given.lower() == "none":
            return None
        for p in have:
            if p.lower() == given.lower() or slug(p, "project") == slug(given, "project"):
                return p
        raise Stop("There is no project page called '%s'. Projects: %s. Use --project none if it "
                   "belongs to none. A project page is a file you make by hand in Projects."
                   % (one_line(given)[:40], ", ".join(have) or "none yet"))
    low = " " + re.sub(r"[^a-z0-9]+", " ", job.lower()) + " "
    found = [p for p in have if " " + re.sub(r"[^a-z0-9]+", " ", p.lower()).strip() + " " in low]
    if len(found) == 1:
        return found[0]
    raise Stop("Which project is this job for? Add --project NAME (%s) or --project none."
               % (", ".join(have) or "none yet"))


# ---------- commands ----------

def cmd_init(args):
    real = notebook_path()
    if os.path.exists(os.path.join(real, "team.txt")):
        raise Stop("There is already a notebook here (%s). Add a member by adding a line to team.txt." % real)
    names = []
    for n in args.names:
        n = clean("The name", n)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ]{0,39}", n):
            raise Stop("A name has letters, numbers and spaces only: %s" % n[:40])
        if n.lower() in [x.lower() for x in names]:
            raise Stop("That name is there twice: %s" % n)
        names.append(n)
    for folder in ("Team", "Tasks", "Log", "Knowledge", "Projects"):
        os.makedirs(os.path.join(real, folder), exist_ok=True)
    for n in names:
        page = os.path.join(real, "Team", n + ".md")
        if not os.path.exists(page):
            save(page, "# %s\n- Doing now: nothing\n" % n)
    if not os.path.exists(os.path.join(real, "Decisions.md")):
        save(os.path.join(real, "Decisions.md"), "# Decisions\n")
    save(os.path.join(real, "team.txt"), "\n".join(names) + "\n")
    print("Made a notebook for %s in %s" % (", ".join(names), real))
    return 0


def cmd_check(args):
    root = root_dir()
    query = clean("The search words", args.words)
    q = words(query) or set(re.findall(r"[a-z0-9]+", query.lower()))
    print(NOTE_LINE)
    hits = []
    for t in all_tasks(root):
        # label words (Started, What changed ...) are not content
        body = re.sub(r"(?m)^(?:- )?[A-Z][A-Za-z ]{1,30}?:", " ", read(t["path"])).lower()
        title = (t["job"] + " " + t["stem"]).lower()
        score = sum(1 for w in q if re.search(r"(?<![a-z0-9])" + re.escape(w), title + " " + body))
        if score:
            named = sum(1 for w in q if re.search(r"(?<![a-z0-9])" + re.escape(w), title))
            hits.append((-score, -named, t))
    hits.sort(key=lambda h: (h[0], h[1], h[2]["stem"]))
    best = -hits[0][0] if hits else 0
    shown = [h for h in hits if best < 2 or -h[0] >= 2 or h[1] < 0][:20]
    print("Jobs that match '%s': %d, best first" % (query, len(hits)))
    for _, _, t in shown:
        print("  " + task_line(t))
    if len(hits) > len(shown):
        print("  ... and %d weaker matches. Use more exact words to see them." % (len(hits) - len(shown)))
    other = []
    places = [("Decisions.md", inside(root, "Decisions.md"))]
    for folder in ("Log", "Projects"):
        d = os.path.join(root, folder)
        if os.path.isdir(d):
            for n in sorted(os.listdir(d)):
                if n.endswith(".md") and not n.startswith("."):
                    places.append((folder + "/" + n, os.path.join(d, n)))
    for label, path in places:
        if not os.path.isfile(path):
            continue
        stamp = ""
        for line in read(path).splitlines():
            if line.startswith("## "):
                stamp = line[3:].strip()
                continue
            if any(w in line.lower() for w in q):
                other.append("  %s%s: %s" % (label, " " + stamp if stamp else "", one_line(line)[:200]))
    print("Other notes that match (Log, Decisions, Projects): %d" % len(other))
    for line in other[:40]:
        print(line)
    if len(other) > 40:
        print("  ... and %d more" % (len(other) - 40))
    if not hits and not other:
        print("Nothing found. Try two or three different words before you start.")
    return 0


def cmd_start(args):
    root = root_dir()
    name = real_name(args.name)
    job = clean("The job", args.job)
    files = clean("--files", args.files)
    anyway = clean("--anyway", args.anyway, need=False) if args.anyway is not None else None
    if args.anyway is not None and not anyway:
        raise Stop("--anyway needs a reason.")
    project = pick_project(root, args.project, job)
    job_slug = slug(job, "job")
    stamp = now_text()

    tasks = all_tasks(root)
    mine_open = [t for t in tasks if t["who"] == name and stem_slug(t["stem"]) == job_slug
                 and t["status"] in ("paused", "waiting", "failed")]
    close = [t for t in tasks if t["status"] in BLOCKING and similar(job, t) and t not in mine_open]

    if close and not anyway:
        print("STOPPED. A similar job is already in the notebook:")
        for t in close:
            print("  " + task_line(t))
        print("Nothing was written. Say who has it. If this really is a different job,")
        print('run it again with --anyway "reason" and the reason is saved.')
        return 3

    page_path, page = page_text(root, name)
    if mine_open:
        # Picking your own paused, waiting or failed job back up.
        t = sorted(mine_open, key=lambda x: x["stem"])[-1]
        task_path = inside(root, "Tasks", t["stem"] + ".md")
        text = set_field(read(task_path), "Status", "doing")
        text = add_line(text, "Picked up again: %s. Files it will touch: %s" % (stamp, files))
        if anyway:
            text = add_line(text, "Started anyway because: %s" % anyway)
        stem = t["stem"]
        new_page = set_page_line(page, "Doing now", "%s %s" % (job, link("Tasks", stem, "task")), stamp)
        save(task_path, text)
        save(page_path, new_page)
        print("Picked up again: Tasks/%s.md (status doing). Updated Team/%s.md." % (stem, name))
        return 0

    stem = "%s-%s" % (job_slug, datetime.date.today().strftime("%m-%d-%Y"))
    task_path = inside(root, "Tasks", stem + ".md")
    lines = ["Job: %s" % job,
             "Who: %s" % link("Team", name),
             "Project: %s" % (link("Projects", project) if project else "none"),
             "Status: doing",
             "Started: %s" % stamp,
             "Files it will touch: %s" % files]
    if anyway:
        lines.append("Started anyway because: %s" % anyway)
        lines.append("Similar jobs seen: %s" % ", ".join(link("Tasks", t["stem"]) for t in close))
    new_page = set_page_line(page, "Doing now", "%s %s" % (job, link("Tasks", stem, "task")), stamp)
    try:
        # "x" = create only if it is not there. Two members at the same moment: one wins.
        with open(task_path, "x", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        t = parse_task(task_path)
        print("STOPPED. Somebody was faster, this task file already exists:")
        print("  " + task_line(t))
        print("Nothing was written.")
        return 3
    save(page_path, new_page)
    print("Started. Wrote Tasks/%s.md and set 'Doing now' on Team/%s.md." % (stem, name))
    return 0


def cmd_finish(args):
    root = root_dir()
    name = real_name(args.name)
    job = clean("The job", args.job)
    changed = clean("--changed", args.changed)
    files = clean("--files", args.files)
    tested = clean("--tested", args.tested, need=False)
    undo = clean("--undo", args.undo)
    left = clean("--left", args.left)
    status = args.status
    if status == "done" and (not tested or re.match(r"(?i)^(not[ -]?tested|untested|no|none|n/?a)\b", tested)):
        raise Stop("Refused: a job is only 'done' when it was tested. Say how it was tested, "
                   "or use --status paused, waiting or failed.")
    if not tested:
        tested = "not tested"

    wanted = re.sub(r"\.md$", "", os.path.basename(job))
    job_slug = slug(job, "job")
    found = [t for t in all_tasks(root) if t["stem"] == wanted or stem_slug(t["stem"]) == job_slug]
    if not found:
        raise Stop("I can't find a task file for that job. Use 'start' first, or give the "
                   "task file name (like short-name-01-31-2030).")
    mine = [t for t in found if t["who"] == name]
    if not mine:
        raise Stop("That task belongs to %s. You can only change your own tasks. Nothing was changed."
                   % ", ".join(sorted(set(t["who"] for t in found))))
    opened = [t for t in mine if t["status"] != "done"]
    if not opened:
        raise Stop("That task is already done. Logs only grow: start a new job for more work.")
    t = sorted(opened, key=lambda x: (x["status"] == "doing", x["stem"]))[-1]

    stamp = now_text()
    shown = status
    task_path = inside(root, "Tasks", t["stem"] + ".md")
    text = set_field(read(task_path), "Status", shown)
    for line in ("Finished: %s (%s)" % (stamp, shown), "What changed: %s" % changed,
                 "Files: %s" % files, "Tested: %s" % tested, "Undo: %s" % undo,
                 "What is left: %s" % left):
        text = add_line(text, line)

    page_path, page = page_text(root, name)
    task_link = link("Tasks", t["stem"], "task")
    others = [o for o in all_tasks(root) if o["who"] == name and o["status"] == "doing" and o["stem"] != t["stem"]]
    if others:
        o = others[-1]
        page = set_page_line(page, "Doing now", "%s %s" % (o["job"], link("Tasks", o["stem"], "task")),
                             o["started"] or None)
    else:
        page = set_page_line(page, "Doing now", "nothing")
    page = set_page_line(page, "Finished last", "%s, %s %s" % (t["job"], shown, task_link), stamp)
    if status == "waiting":
        page = set_page_line(page, "Waiting on", "an answer about %s %s" % (t["job"], task_link), stamp)

    log_path, log = log_text(root, name)
    project = t["project"]
    entry = ["", "## %s" % stamp,
             "%s: %s %s%s" % (shown.upper(), t["job"], task_link,
                              " for %s" % link("Projects", project) if project and project != "none" else ""),
             "- What changed: %s" % changed, "- Files: %s" % files, "- Tested: %s" % tested,
             "- Undo: %s" % undo, "- What is left: %s" % left]
    log = log.rstrip("\n") + "\n" + "\n".join(entry) + "\n"

    save(task_path, text)
    save(page_path, page)
    save(log_path, log)
    print("Saved as %s. Updated Tasks/%s.md, Team/%s.md and Log/%s.md." % (shown, t["stem"], name, name))
    return 0


def parse_when(text):
    n = re.match(r"(\d{2})-(\d{2})-(\d{4})(?: (\d{1,2}):(\d{2}) ([AP])M)?", text or "")
    if n:
        h = 23 if n.group(4) is None else int(n.group(4)) % 12 + (12 if n.group(6) == "P" else 0)
        try:
            return datetime.datetime(int(n.group(3)), int(n.group(1)), int(n.group(2)), h, int(n.group(5) or 59))
        except ValueError:
            return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", text or "")
    if not m:
        return None
    try:
        return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                 int(m.group(4) or 23), int(m.group(5) or 59))
    except ValueError:
        return None



def cmd_next(args):
    root = root_dir()
    name = real_name(args.name)
    text = clean("Next", args.text)
    p = os.path.join(root, "Team", name + ".md")
    save(p, set_page_line(page_text(root, name)[1], "Next", text))
    print("Next set for %s: %s" % (name, text))

def cmd_waiting(args):
    root = root_dir()
    name = real_name(args.name)
    text = clean("Waiting on", args.text)
    p = os.path.join(root, "Team", name + ".md")
    save(p, set_page_line(page_text(root, name)[1], "Waiting on", text, stamp=now_text()))
    print("Waiting on set for %s: %s" % (name, text))

def cmd_now(args):
    root = root_dir()
    print(NOTE_LINE)
    tasks = all_tasks(root)
    for name in NAMES:
        doing = [t for t in tasks if t["who"] == name and t["status"] == "doing"]
        if not doing:
            print("%-17s nothing in Tasks" % (name + ":"))
            continue
        parts = []
        for t in doing:
            when = parse_when(t["started"])
            old = when and (datetime.datetime.now() - when) > datetime.timedelta(hours=24)
            parts.append("%s, since %s%s" % (t["job"], t["started"] or "unknown",
                                             "  [OLD: doing for more than 24 hours, ask before relying on it]" if old else ""))
        print("%-17s %s" % (name + ":", " | ".join(parts)))
    return 0


def cmd_knows(args):
    root = root_dir()
    name = real_name(args.name)
    topic = clean("The topic", args.topic)
    text = clean("The text", args.text)
    source = clean("--source", args.source)
    topic_slug = slug(topic, "topic")
    folder = inside(root, "Knowledge", name)
    path = inside(root, "Knowledge", name, topic_slug + ".md")
    stamp = now_text()
    mark = "CHECKED" if args.checked == "yes" else "FROM MEMORY"
    old = read(path) if os.path.isfile(path) else "# %s\nWhat %s knows about this. Only add at the bottom.\n" % (
        topic, link("Team", name))
    new = old.rstrip("\n") + "\n\n## %s\n%s\n- Source: %s\n- %s\n" % (stamp, text, source, mark)
    if not os.path.isdir(folder):
        os.mkdir(folder)
    save(path, new)
    print("Added to Knowledge/%s/%s.md (%s)." % (name, topic_slug, mark))
    return 0


def main(argv):
    p = argparse.ArgumentParser(prog="team.py", description="A shared notebook for a team. " + NOTE_LINE)
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("init", help="make a new notebook")
    a.add_argument("names", nargs="+")
    a = sub.add_parser("check", help="search before a job")
    a.add_argument("words")
    a = sub.add_parser("start", help="claim a job")
    a.add_argument("name"); a.add_argument("job")
    a.add_argument("--files", required=True)
    a.add_argument("--project")
    a.add_argument("--anyway")
    a = sub.add_parser("finish", help="close a job")
    a.add_argument("name"); a.add_argument("job")
    a.add_argument("--status", required=True, choices=["done", "failed", "paused", "waiting"])
    for opt in ("--changed", "--files", "--undo", "--left"):
        a.add_argument(opt, required=True)
    a.add_argument("--tested", default="")
    sub.add_parser("now", help="who is doing what")
    sub.add_parser("next", help="set your Next line: next NAME \"text\"")
    sub.add_parser("waiting", help="set your Waiting on line: waiting NAME \"text\"")
    a = sub.add_parser("knows", help="add to your knowledge")
    a.add_argument("name"); a.add_argument("topic"); a.add_argument("text")
    a.add_argument("--source", required=True)
    a.add_argument("--checked", required=True, choices=["yes", "no"])
    if len(argv) >= 2 and argv[0] in ("next", "waiting"):
        np = argparse.ArgumentParser(prog="team.py %s" % argv[0])
        np.add_argument("name"); np.add_argument("text")
        ns = np.parse_args(argv[1:])
        ns.cmd = argv[0]
        try:
            return {"next": cmd_next, "waiting": cmd_waiting}[argv[0]](ns) or 0
        except Stop as e:
            print("NOT DONE: %s" % e)
            return 2
    args = p.parse_args(argv)
    if not args.cmd:
        p.print_help()
        return 2
    try:
        return {"init": cmd_init, "check": cmd_check, "start": cmd_start, "finish": cmd_finish,
                "now": cmd_now, "knows": cmd_knows,
                "next": cmd_next, "waiting": cmd_waiting}[args.cmd](args)
    except Stop as e:
        print("NOT DONE: %s" % e)
        return 2
    except OSError as e:
        print("NOT DONE: file problem (%s). Check the notebook before trying again." % e.strerror)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
