# canvas-sweep

A Claude Code skill that pulls every Canvas deadline, new lecture file, and lecture-recording transcript into your notes, so you never miss a due date or a lecture.

**Works without a Canvas API token.** It reads Canvas through your own signed-in browser with Claude in Chrome. Many schools, including the University of Michigan, now restrict student API tokens, and Canvas made student tokens expire after 30 days in July 2026. Most Canvas AI tools and MCP servers need one. This skill does not.

## The problem

Every week, each class posts new slides, board photos, recordings and assignments in different folders. Keeping up by hand means clicking through every course, downloading files, and copying due dates. Miss one folder and you miss a lecture or a deadline.

I first automated this as a weekly Claude task. My own log of that task shows why "it runs" is not enough:

- Between Sep 14 and Nov 24, 2026, it ran 30 times. **10 runs stopped** at an expired sign-in or a disconnected browser.
- In **at least 6 runs** it listed new files but never read them. Ten board photos from one course sat unsaved for 4 weeks.
- It **never saved a lecture transcript** after the first week.

Each failure was easy to miss, because a quiet run looked the same as a run with nothing new. This version exists to make failures loud.

## How it works

```
Canvas (files + assignments)  --+
                                +--> scan file --> report.py --> notes (Notion / Obsidian / folder)
Lecture recordings (captions) --+     (JSON)       run report     + deadlines
```

1. **Scan.** Small read-only scripts run in your signed-in Canvas tab and on the recording site. Each saves one JSON file listing every file, assignment due date, and recording caption. No password or token is stored.
2. **Report.** `report.py` compares the scan to what you have already saved. Every item lands in exactly one bucket: to save, changed, already saved, or skipped with a reason. It flags:
   - any source that was not checked (signed out), so a failed run never looks like a quiet week,
   - assignments whose due date moved,
   - gaps in lecture numbers (Lec 17, then Lec 19),
   - transcripts that stop early or are still processing.
3. **Save.** Claude writes one note per lecture: the slide or board content, the full transcript attached, and 5 quiz questions. Each question quotes the exact slide page or transcript timestamp it came from, and `report.py quiz` rejects any quote that is not actually there.
4. **Verify.** A second report must show everything saved as `current`.

It only reads. It never submits, posts, opens quizzes, or touches graded work. It is for studying your own classes, not for doing assignments.

## Results on my own classes (Nov 30, 2026)

- One Canvas scan of 4 courses listed **671 files and 94 assignments in 14 seconds**.
- One recording scan pulled **67 lectures in about 20 seconds, 66 with full captions**. The 67th was recorded that morning and was correctly flagged "still processing", not "missed".
- The first run found **59 lecture transcripts** and **10 board photos** that my old weekly task had never saved, plus **2 lecture numbers missing from Canvas**.
- It also found a due date that had been posted after my old task last logged it as "undated".
- Two full runs in a row finished with every source checked (exit code 0).
- The quiz checker caught a citation of mine that was off by 5 seconds before it was saved.

I have not timed the manual process, so I make no time-saved claim. `report.py log` records each run's minutes so that number can be measured over a term.

See [examples/sample-run-report.md](examples/sample-run-report.md) for a report built from fake courses.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- [Claude in Chrome](https://claude.com/chrome), signed in to your school's Canvas
- Somewhere to keep notes: Notion (with the Notion connector), an Obsidian vault, or any folder
- Python 3.9+ (standard library only)

Recording transcripts currently support the University of Michigan College of Engineering lecture-capture site (CAEN leccap) only. Canvas files and deadlines work at any Canvas school.

## Setup

1. Copy this folder to `~/.claude/skills/canvas-sweep`.
2. Pick this term's classes. In Claude Code, run `/canvas-sweep`: it runs `scripts/list_courses.js` in your Canvas tab, lists every course you are enrolled in, ticks the ones that look like this term's classes, and asks you to confirm. Old courses and non-class pages (library guides, advising, training, clubs) are flagged so they are never swept. Your picks are written to `data/courses.json`. Do this again at the start of each term.
3. Then, in `data/courses.json`, set where notes go and adjust anything you want:
   - `canvas_id`: filled in for you by step 2 (the number in your course URL, `.../courses/<canvas_id>`).
   - `include` / `exclude`: folder or filename patterns for lecture material (regular expressions).
   - `leccap_site`: the key in your recording site URL, `.../leccap/site/<key>`, or `null`.
   - `destination`: `{"type": "folder", "path": "..."}` for Obsidian or plain notes, or `{"type": "notion", "data_source": "..."}`. With the Student Brain Notion template, use its Class Files database here and its Assignments & Exams database as `deadlines`.
4. Sign in to Canvas in Chrome.
5. In Claude Code, run `/canvas-sweep`.

To run it weekly, add it as a scheduled task in the Claude desktop app.

`courses.json`, the saved state, and run reports are in `.gitignore`. Nothing about your courses leaves your machine except what you choose to save in your own notes.

## Tests

```
python -m unittest discover -s tests
```

19 tests run on fake data, with no Canvas account needed.

## Limits

- Uncaptioned audio, drawings that only appear on video, and unreadable handwriting are not captured.
- Board photos and scanned PDFs are read by Claude from an image, so check anything marked `[unreadable]`.
- Lecture slides and recordings belong to your instructors and school. This tool is for your own personal study. Do not share the notes it makes.

## License

MIT
