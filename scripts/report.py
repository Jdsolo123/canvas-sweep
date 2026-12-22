"""Run report, sync state, time log and quiz-citation check. Standard library only.

Exit codes: 0 every source checked, 1 setup error, 2 partial (something not checked or incomplete).
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

OK, SETUP, PARTIAL = 0, 1, 2
LECTURE_NO = re.compile(r"lec(?:ture)?[ _\-]*0*(\d+)", re.I)
MAX_GAP_S = 300
MIN_COVERAGE = 0.9


def load(path, default=None):
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise SystemExit(f"setup error: missing {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        print(f"setup error: {path} is not valid JSON ({e})", file=sys.stderr)
        raise SystemExit(SETUP)


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def seconds(stamp):
    total = 0
    for part in str(stamp).split(":"):
        total = total * 60 + int(float(part))
    return total


def transcript_check(rec):
    """Return (stats text, list of problems) for one recording's cue timestamps."""
    cues = cue_seconds(rec)
    if not cues:
        why = "captions still processing, retry later" if rec.get("caption_status") == "processing" else "no transcript (no captions published)"
        return "0 cues", [why]
    gap = max((b - a for a, b in zip(cues, cues[1:])), default=0)
    problems = []
    if gap > MAX_GAP_S:
        problems.append(f"gap of {gap // 60} min")
    length = rec.get("duration")
    length = (int(length) if isinstance(length, (int, float)) else seconds(length)) if length else None
    if not length:
        problems.append("video length unknown, end not verified")
    elif cues[-1] < MIN_COVERAGE * length:
        problems.append(f"stops at {cues[-1] * 100 // length}% of video")
    return f"{len(cues)} cues, {cues[0] // 60}-{cues[-1] // 60} min", problems


def cue_seconds(rec):
    """leccap-scan files carry captions as [seconds, text]; hand-built scans carry cue_times as 'mm:ss'."""
    if rec.get("captions"):
        return [int(c[0]) for c in rec["captions"]]
    return [seconds(c) for c in rec.get("cue_times", [])]


def stamp(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def transcript_text(rec):
    """Cue lines in the '[mm:ss] text' form the quiz check reads."""
    return "\n".join(f"[{stamp(t)}] {x.strip()}" for t, x in rec.get("captions", []) if x.strip(" ."))


def matches(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


def pdf_twin(f, files):
    """A .docx or .pptx is a duplicate only when the same folder holds a PDF with the same name."""
    stem, _, ext = f["name"].lower().rpartition(".")
    return ext in ("docx", "pptx") and any(
        g["folder"] == f["folder"] and g["name"].lower() == stem + ".pdf" for g in files)


def classify(config, scan, state):
    """Every item seen on a source lands in exactly one row. Nothing is dropped silently."""
    rows, problems, notices = [], [], []
    seen_items = state.get("items", {})
    for course in config["courses"]:
        name = course["name"]
        got = scan.get(name, {})
        numbers = set()

        canvas = got.get("canvas") or {"status": "not checked"}
        if canvas["status"] != "ok":
            problems.append(f"{name}: Canvas NOT checked ({canvas['status']})")
        files = canvas.get("files", [])
        if canvas["status"] == "ok" and canvas.get("total", len(files)) != len(files):
            problems.append(f"{name}: scan holds {len(files)} of {canvas['total']} files, rescan")
        outside = 0
        for f in files:
            path = f"{f['folder']}/{f['name']}"
            uid = f"canvas:{f['id']}"
            fingerprint = f"{f['modified']}|{f['size']}"
            if matches(course.get("exclude", []), path) or not matches(course.get("include", []), path):
                outside += 1
                continue
            if pdf_twin(f, files):
                status, why = "skipped", "same name as a PDF in this folder"
            elif not f["name"].lower().endswith(tuple(course.get("types", [".pdf"]))):
                status, why = "skipped", "file type not handled"
            else:
                old = seen_items.get(uid)
                status = "new" if not old else "current" if old["fingerprint"] == fingerprint else "changed"
                why = ""
                m = LECTURE_NO.search(f["name"])
                if m:
                    numbers.add(int(m.group(1)))
            rows.append(dict(course=name, uid=uid, title=path, fingerprint=fingerprint, status=status, note=why))

        for a in canvas.get("assignments", []):
            uid, due = f"assignment:{a['id']}", a.get("due") or "undated"
            old = seen_items.get(uid)
            if not old:
                status, note = "new", ""
            elif old["fingerprint"] == due:
                status, note = "current", ""
            else:
                status, note = "changed", f"DUE DATE MOVED from {old['fingerprint']}"
                notices.append(f"{name}: {a['name']}: due date moved {old['fingerprint']} to {due}")
            rows.append(dict(course=name, uid=uid, title=(f"Due {due[:16].replace('T', ' ')}Z" if a.get("due") else "Undated") + f" | {a['name']}",
                             fingerprint=due, status=status, note=note, kind="deadline"))
        if outside:
            rows.append(dict(course=name, uid="", title=f"{outside} file(s)", fingerprint="", status="skipped",
                             note="outside the lecture folders in config"))
        if numbers:
            gaps = sorted(set(range(min(numbers), max(numbers) + 1)) - numbers)
            if gaps:
                notices.append(f"{name}: no lecture file for number(s) {', '.join(map(str, gaps))} (check Canvas)")

        if not course.get("leccap_site"):
            rows.append(dict(course=name, uid="", title="(no recordings configured)", fingerprint="",
                             status="no recording", note=""))
            continue
        leccap = got.get("leccap") or {"status": "not checked"}
        if leccap["status"] != "ok":
            problems.append(f"{name}: leccap NOT checked ({leccap['status']})")
        for rec in leccap.get("recordings", []):
            uid = f"leccap:{rec['key']}"
            old = seen_items.get(uid)
            if old and not cue_seconds(rec):
                status, note = "current", "saved earlier, not re-read"
                fingerprint = old["fingerprint"]
            else:
                stats, bad = transcript_check(rec)
                fingerprint = str(len(cue_seconds(rec)))
                if bad:
                    status, note = "partial", f"{stats}; {'; '.join(bad)}"
                    (notices if rec.get("caption_status") == "processing" else problems).append(
                        f"{name}: {rec['title']}: {'; '.join(bad)}")
                else:
                    status = "new" if not old else "current" if old["fingerprint"] == fingerprint else "changed"
                    note = stats
            rows.append(dict(course=name, uid=uid, title=rec["title"], fingerprint=fingerprint,
                             status=status, note=note))
        if leccap["status"] == "ok" and not leccap.get("recordings"):
            problems.append(f"{name}: leccap returned zero recordings, check the site key")
    return rows, problems, notices


def render(rows, problems, when, notices=()):
    code = PARTIAL if problems else OK
    count = {}
    for r in rows:
        count[r["status"]] = count.get(r["status"], 0) + 1
    lines = [f"# Run report {when}", "",
             f"**Result: {'PARTIAL' if code else 'COMPLETE'}** (exit {code})",
             "Counts: " + ", ".join(f"{k} {v}" for k, v in sorted(count.items())), ""]
    if problems:
        lines += ["## Missed or unverified", *[f"- {p}" for p in problems], ""]
    if notices:
        lines += ["## Look at these", *[f"- {p}" for p in notices], ""]
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    soon = sorted(f"{r['title']} ({r['course']})" for r in rows if r.get("kind") == "deadline" and r["fingerprint"] != "undated"
                  and now.isoformat() <= r["fingerprint"][:19] <= (now + dt.timedelta(days=14)).isoformat())
    if soon:
        lines += ["## Due in the next 14 days", *[f"- {t}" for t in soon], ""]
    for title, wanted in (("To save", ("new", "changed")),
                          ("Incomplete transcripts", ("partial",)),
                          ("Already saved", ("current",)),
                          ("Skipped, with reason", ("skipped", "no recording"))):
        part = [r for r in rows if r["status"] in wanted]
        if part:
            lines += [f"## {title} ({len(part)})"]
            lines += [f"- {r['course']} | {r['status']} | {r['title']}" + (f" | {r['note']}" if r["note"] else "")
                      for r in part]
            lines.append("")
    return "\n".join(lines), code


def week_of(day):
    year, week, _ = dt.date.fromisoformat(day).isocalendar()
    return f"{year}-W{week:02d}"


def time_saved(config, runs):
    """Minutes saved per ISO week. Returns 'not measured' until a hand-timed baseline exists."""
    base = config.get("manual_minutes", {})
    weeks = {}
    for run in runs:
        w = weeks.setdefault(week_of(run["date"]), {"pdf": 0, "transcript": 0, "spent": 0, "timed": True})
        w["pdf"] += run.get("pdf", 0)
        w["transcript"] += run.get("transcript", 0)
        if run.get("your_minutes") is None:
            w["timed"] = False
        else:
            w["spent"] += run["your_minutes"]
    out = {}
    for key, w in sorted(weeks.items()):
        needed = [k for k in ("pdf", "transcript") if w[k]]
        if not w["timed"] or any(base.get(k) is None for k in needed):
            out[key] = "not measured"
        else:
            out[key] = round(sum(w[k] * base[k] for k in needed) - w["spent"], 1)
    return out


def squash(text):
    return " ".join(text.split()).lower()


def check_quiz(questions, source):
    """Source uses '=== p.N ===' page markers or '[mm:ss]' cue markers. Return list of failures."""
    marker = re.compile(r"^(?:=== (p\.\d+) ===|\[(\d+(?::\d\d){1,2})\])", re.M)
    hits = list(marker.finditer(source))
    spans = {}
    for i, m in enumerate(hits):
        label = m.group(1) or m.group(2)
        # a cited quote may run into the next two cues, never across more than one page
        reach = i + (1 if m.group(1) else 3)
        end = hits[reach].start() if reach < len(hits) else len(source)
        spans[label] = squash(marker.sub(" ", source[m.end():end]))
    bad = []
    for n, q in enumerate(questions, 1):
        cite, quote = q.get("cite", ""), squash(q.get("quote", ""))
        if cite not in spans:
            bad.append(f"Q{n}: citation '{cite}' not found in source")
        elif len(quote) < 12:
            bad.append(f"Q{n}: supporting quote missing or too short")
        elif quote not in spans[cite]:
            bad.append(f"Q{n}: quote is not at {cite}")
    if not questions:
        bad.append("no questions in file")
    return bad


DEFAULT_INCLUDE = ["lec", "slide", "notes?", "week", "module", "board"]


def course_menu(listed):
    """Numbered list of enrolled courses, this term's best guesses ticked."""
    lines = []
    for i, c in enumerate(listed, 1):
        mark = "[x]" if c.get("guess") else "[ ]"
        why = f"  ({', '.join(c['why'])})" if c.get("why") else ""
        term = c.get("term") or "no term"
        lines.append(f"{i:>2}. {mark} {c['name']} | {term} | {c.get('assignments', '?')} assignments{why}")
    return lines


def pick_courses(config, listed, picks):
    """Write only the picked courses into config, keeping settings for courses already there."""
    old = {c.get("canvas_id"): c for c in config.get("courses", [])}
    chosen = []
    for n in picks:
        if not 1 <= n <= len(listed):
            raise SystemExit(f"setup error: no course number {n}")
        c = listed[n - 1]
        kept = old.get(c["canvas_id"])
        chosen.append(kept or {"name": c.get("code") or c["name"], "canvas_id": c["canvas_id"],
                               "leccap_site": None, "include": list(DEFAULT_INCLUDE), "exclude": [],
                               "types": [".pdf", ".pptx"]})
    config["courses"] = chosen
    config["term_picked"] = dt.date.today().isoformat()
    return config


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", default=str(Path(__file__).resolve().parent.parent / "data"))
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report"); r.add_argument("scan", nargs="+")
    m = sub.add_parser("mark"); m.add_argument("uid"); m.add_argument("fingerprint"); m.add_argument("url")
    t = sub.add_parser("log"); t.add_argument("--pdf", type=int, default=0)
    t.add_argument("--transcript", type=int, default=0); t.add_argument("--run-minutes", type=float)
    x = sub.add_parser("transcripts", help="write one [mm:ss] text file per recording to a folder")
    x.add_argument("scan"); x.add_argument("out")
    q = sub.add_parser("quiz"); q.add_argument("questions"); q.add_argument("source")
    c = sub.add_parser("courses", help="list enrolled courses from list_courses.js, then --pick this term's")
    c.add_argument("listing"); c.add_argument("--pick", help="comma-separated numbers from the list, e.g. 1,3,4")
    a = p.parse_args(argv)
    data = Path(a.data)
    today = dt.date.today().isoformat()

    if a.cmd == "quiz":
        bad = check_quiz(load(a.questions), Path(a.source).read_text(encoding="utf-8-sig"))
        print("\n".join(bad) or "all citations verified")
        return PARTIAL if bad else OK

    if a.cmd == "transcripts":
        out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
        n = 0
        for course, src in load(a.scan).items():
            for rec in src.get("leccap", {}).get("recordings", []):
                text = transcript_text(rec)
                if text:
                    (out / f"{rec['key']}.txt").write_text(f"# {course} | {rec['title']}" + chr(10) + text + chr(10), encoding="utf-8")
                    n += 1
        print(f"{n} transcripts written to {out}")
        return OK

    if a.cmd == "courses":
        listed = load(a.listing)
        if not a.pick:
            print("\n".join(course_menu(listed)))
            print("Ask the user which of these they are taking this term, then rerun with --pick.")
            return OK
        example = Path(__file__).resolve().parent.parent / "data" / "courses.example.json"
        if (data / "courses.json").exists():
            config = load(data / "courses.json")
        else:
            config = load(example)
            config["courses"] = []
        picks = [int(x) for x in a.pick.replace(" ", "").split(",") if x]
        save(data / "courses.json", pick_courses(config, listed, picks))
        print(f"saved {len(picks)} courses to {data / 'courses.json'}; set leccap_site and include patterns if needed")
        return OK

    config = load(data / "courses.json")
    state = load(data / "state.json", {"items": {}})
    if a.cmd == "report":
        scan = {}
        for part in a.scan:
            for course, sources in load(part).items():
                scan.setdefault(course, {}).update(sources)
        rows, problems, notices = classify(config, scan, state)
        text, code = render(rows, problems, dt.datetime.now().strftime("%Y-%m-%d %H:%M"), notices)
        out = data / "reports" / f"{dt.datetime.now():%Y%m%d-%H%M%S}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        save(data / "last_rows.json", rows)
        sys.stdout.reconfigure(encoding="utf-8")
        print(text, f"\nsaved: {out}")
        return code
    if a.cmd == "mark":
        state["items"][a.uid] = {"fingerprint": a.fingerprint, "url": a.url, "saved": today}
        save(data / "state.json", state)
        return OK
    runs = load(data / "runs.json", [])
    runs.append({"date": today, "pdf": a.pdf, "transcript": a.transcript, "your_minutes": a.run_minutes})
    save(data / "runs.json", runs)
    for week, saved in time_saved(config, runs).items():
        print(week, saved if isinstance(saved, str) else f"{saved} min saved")
    return OK


if __name__ == "__main__":
    sys.exit(main())
