import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import report as r  # noqa: E402


def _classify3(*a):
    rows, problems, notices = r.classify(*a)
    return rows, problems + notices


r.classify3 = _classify3

CONFIG = {"manual_minutes": {"pdf": 6, "transcript": 10}, "courses": [
    {"name": "FAKE 101", "leccap_site": "x", "include": ["^Lectures/"], "exclude": ["Old"], "types": [".pdf"]},
    {"name": "FAKE 202", "leccap_site": None, "include": ["^Lectures/"]}]}


def pdf(i, name, folder="Lectures", modified="2026-01-01"):
    return {"id": i, "name": name, "folder": folder, "modified": modified, "size": 10}


def rec(times, duration="10:00"):
    return {"key": "k", "title": "Rec 1", "duration": duration, "cue_times": times}


def scan(files, recs, leccap="ok"):
    return {"FAKE 101": {"canvas": {"status": "ok", "files": files},
                         "leccap": {"status": leccap, "recordings": recs}},
            "FAKE 202": {"canvas": {"status": "ok", "files": []}}}


FULL = ["0:05", "4:00", "8:00", "9:50"]


class Report(unittest.TestCase):
    def test_new_changed_current_skipped(self):
        state = {"items": {"canvas:1": {"fingerprint": "2026-01-01|10"},
                           "canvas:2": {"fingerprint": "2025-12-01|10"}}}
        files = [pdf(1, "Lec 1.pdf"), pdf(2, "Lec 2.pdf"), pdf(3, "Lec 3.pdf"),
                 pdf(4, "syllabus.pdf", "Admin"), pdf(5, "Lec 3.docx")]
        rows, problems = r.classify3(CONFIG, scan(files, [rec(FULL)]), state)
        got = {x["uid"]: x["status"] for x in rows if x["uid"]}
        self.assertEqual(got, {"canvas:1": "current", "canvas:2": "changed", "canvas:3": "new",
                               "canvas:5": "skipped", "leccap:k": "new"})
        self.assertEqual(problems, [])
        self.assertIn("no recording", [x["status"] for x in rows])

    def test_signed_out_is_partial(self):
        rows, problems = r.classify3(CONFIG, scan([], [], "signed out"), {})
        self.assertIn("leccap NOT checked", problems[0])
        self.assertEqual(r.render(rows, problems, "now")[1], r.PARTIAL)

    def test_missing_course_in_scan_is_flagged(self):
        _, problems = r.classify3(CONFIG, {}, {})
        self.assertTrue(any("FAKE 202: Canvas NOT checked" in p for p in problems))

    def test_lecture_number_gap(self):
        _, problems = r.classify3(CONFIG, scan([pdf(1, "lec_1.pdf"), pdf(3, "lec_3.pdf")], [rec(FULL)]), {})
        self.assertTrue(any("number(s) 2" in p for p in problems))

    def test_truncated_and_empty_transcripts(self):
        for times, needle in ((["0:05", "2:00"], "stops at 20%"), ([], "no transcript")):
            rows, problems = r.classify3(CONFIG, scan([], [rec(times)]), {})
            self.assertTrue(any(needle in p for p in problems), problems)
            self.assertEqual(rows[0]["status"], "partial")

    def test_unknown_length_is_not_called_complete(self):
        _, problems = r.classify3(CONFIG, scan([], [rec(FULL, None)]), {})
        self.assertTrue(any("end not verified" in p for p in problems))


class LeccapFile(unittest.TestCase):
    def test_real_shape(self):
        good = {"key": "a", "title": "t", "duration": 600.0, "caption_status": "ready",
                "captions": [[5, "hi"], [200, "x"], [400, "y"], [590, "end"]]}
        waiting = {"key": "b", "title": "t2", "duration": 600.0, "caption_status": "processing", "captions": []}
        rows, problems = r.classify3(CONFIG, scan([], [good, waiting]), {})
        got = {x["uid"]: x["status"] for x in rows if x["uid"]}
        self.assertEqual(got, {"leccap:a": "new", "leccap:b": "partial"})
        self.assertTrue(any("still processing" in p for p in problems))
        self.assertEqual(r.transcript_text(good).splitlines()[0], "[0:05] hi")


class Deadlines(unittest.TestCase):
    def test_moved_due_date_is_flagged(self):
        data = scan([], [rec(FULL)])
        data["FAKE 101"]["canvas"]["assignments"] = [{"id": 7, "name": "HW 3", "due": "2026-12-02T04:59:00Z"}]
        state = {"items": {"assignment:7": {"fingerprint": "2026-12-01T04:59:00Z"}}}
        rows, notes = r.classify3(CONFIG, data, state)
        self.assertEqual([x["status"] for x in rows if x["uid"] == "assignment:7"], ["changed"])
        self.assertTrue(any("due date moved" in n for n in notes))

    def test_processing_captions_do_not_fail_the_run(self):
        waiting = {"key": "b", "title": "t", "duration": 600, "caption_status": "processing", "captions": []}
        rows, problems, notices = r.classify(CONFIG, scan([], [waiting]), {})
        self.assertEqual(problems, [])
        self.assertTrue(notices)


class Listing(unittest.TestCase):
    def test_short_scan_is_caught(self):
        data = scan([pdf(1, "Lec 1.pdf")], [rec(FULL)])
        data["FAKE 101"]["canvas"]["total"] = 3
        self.assertTrue(any("1 of 3 files" in p for p in r.classify3(CONFIG, data, {})[1]))

    def test_docx_only_lecture_is_not_dropped_as_twin(self):
        config = {"courses": [dict(CONFIG["courses"][0], types=[".pdf", ".docx"], leccap_site=None)]}
        files = [pdf(1, "Lec 1.pdf"), pdf(2, "Lec 1.docx"), pdf(3, "Lec 2.docx")]
        got = {x["uid"]: x["status"] for x in r.classify3(config, scan(files, []), {})[0] if x["uid"]}
        self.assertEqual(got, {"canvas:1": "new", "canvas:2": "skipped", "canvas:3": "new"})


class TimeSaved(unittest.TestCase):
    def test_measured(self):
        runs = [{"date": "2026-11-30", "pdf": 2, "transcript": 1, "your_minutes": 5}]
        self.assertEqual(r.time_saved(CONFIG, runs), {"2026-W49": 17})

    def test_not_measured_without_baseline_or_timing(self):
        runs = [{"date": "2026-11-30", "pdf": 1, "your_minutes": 5}]
        self.assertEqual(r.time_saved({"manual_minutes": {"pdf": None}}, runs), {"2026-W49": "not measured"})
        runs[0]["your_minutes"] = None
        self.assertEqual(r.time_saved(CONFIG, runs), {"2026-W49": "not measured"})


class Quiz(unittest.TestCase):
    SOURCE = "=== p.1 ===\nThe widget stores blue energy.\n=== p.2 ===\nGadgets spin clockwise daily.\n"
    CUES = "[0:05] the first law says\n[0:09] energy is conserved\n[0:15] always\n"

    def q(self, cite, quote):
        return [{"q": "?", "a": "!", "cite": cite, "quote": quote}]

    def test_pass(self):
        self.assertEqual(r.check_quiz(self.q("p.1", "widget stores blue energy"), self.SOURCE), [])
        self.assertEqual(r.check_quiz(self.q("0:05", "law says energy is conserved"), self.CUES), [])

    def test_wrong_place_or_invented(self):
        self.assertTrue(r.check_quiz(self.q("p.2", "widget stores blue energy"), self.SOURCE))
        self.assertTrue(r.check_quiz(self.q("p.9", "widget stores blue energy"), self.SOURCE))
        self.assertTrue(r.check_quiz(self.q("p.1", "widgets are made of cheese"), self.SOURCE))
        self.assertTrue(r.check_quiz([], self.SOURCE))


class CoursePicker(unittest.TestCase):
    LISTED = [
        {"canvas_id": 1, "name": "CHE 330 W27", "code": "CHE 330", "term": "Winter 2027", "assignments": 12, "guess": True, "why": []},
        {"canvas_id": 2, "name": "Shapiro Library Resources", "code": "LIB", "term": "Default Term", "assignments": 0,
         "guess": False, "why": ["name looks like a non-class page", "no assignments", "no real term"]},
        {"canvas_id": 3, "name": "CHEM 210 F26", "code": "CHEM 210", "term": "Fall 2026", "assignments": 40,
         "guess": False, "why": ["term ended"]},
    ]

    def test_menu_ticks_guesses_and_says_why(self):
        lines = r.course_menu(self.LISTED)
        self.assertTrue(lines[0].startswith(" 1. [x] CHE 330"))
        self.assertIn("[ ]", lines[1]); self.assertIn("non-class", lines[1])
        self.assertIn("term ended", lines[2])

    def test_pick_keeps_only_picked_and_old_settings(self):
        config = {"destination": {"type": "folder", "path": "x"},
                  "courses": [{"name": "CHE 330", "canvas_id": 1, "leccap_site": "abc", "include": ["^Slides/"]},
                              {"name": "OLD", "canvas_id": 9}]}
        out = r.pick_courses(config, self.LISTED, [1])
        self.assertEqual([c["canvas_id"] for c in out["courses"]], [1])
        self.assertEqual(out["courses"][0]["leccap_site"], "abc")
        self.assertEqual(out["destination"]["path"], "x")

    def test_pick_new_course_gets_defaults(self):
        out = r.pick_courses({"courses": []}, self.LISTED, [3])
        c = out["courses"][0]
        self.assertEqual(c["name"], "CHEM 210")
        self.assertTrue(r.matches(c["include"], "Lectures/Lec 12.pdf"))

    def test_bad_number(self):
        with self.assertRaises(SystemExit):
            r.pick_courses({"courses": []}, self.LISTED, [7])


if __name__ == "__main__":
    unittest.main()
