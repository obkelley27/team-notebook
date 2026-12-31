"""Tests for team.py. They run on throw-away notebooks in a temporary folder:  python3 test_team.py"""
import os, shutil, subprocess, sys, tempfile, unittest

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "team.py")


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="team-test-")
        self.book = os.path.join(self.dir, "notebook")
        self.env = dict(os.environ, TEAM_NOTEBOOK=self.book)
        self.assertEqual(self.run_tool("init", "Ada", "Helper 1", "Helper 2")[0], 0)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_tool(self, *args):
        r = subprocess.run([sys.executable, TOOL] + list(args), env=self.env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def snapshot(self):
        out = {}
        for root, _, files in os.walk(self.dir):
            for f in files:
                p = os.path.join(root, f)
                out[p] = open(p, encoding="utf-8").read()
        return out

    def start(self, name, job, *more):
        return self.run_tool("start", name, job, "--files", "notes.txt", "--project", "none", *more)

    def finish(self, name, job, status="done", tested="opened it and counted 12 lines"):
        return self.run_tool("finish", name, job, "--status", status, "--changed", "sorted it", "--files", "notes.txt",
                             "--tested", tested, "--undo", "copy notes.bak back", "--left", "nothing")


class Tests(Base):
    def test_whole_round(self):
        self.assertEqual(self.start("Ada", "Sort the recipe list")[0], 0)
        self.assertIn("Sort the recipe list", self.run_tool("now")[1])
        self.assertIn("DOING", self.run_tool("check", "recipe list")[1])
        self.assertEqual(self.finish("Ada", "Sort the recipe list")[0], 0)
        self.assertIn("DONE", self.run_tool("check", "recipe list")[1])
        self.assertIn("Sort the recipe list", open(os.path.join(self.book, "Log", "Ada.md")).read())

    def test_same_job_is_stopped(self):
        self.start("Helper 1", "Sort the music folder")
        for _ in range(2):                                    # first while it is being done, then when it is done
            before = self.snapshot()
            code, out = self.start("Helper 2", "Sort music folder again")
            self.assertEqual(code, 3, out)
            self.assertIn("Helper 1", out)
            self.assertEqual(before, self.snapshot())
            self.finish("Helper 1", "Sort the music folder")
        self.assertEqual(self.start("Helper 2", "Sort music folder again", "--anyway", "a second opinion was asked for")[0], 0)

    def test_same_moment_only_one_wins(self):
        ps = [subprocess.Popen([sys.executable, TOOL, "start", n, "Count the garden tools", "--files", "none", "--project", "none"],
                               env=self.env, stdout=subprocess.DEVNULL) for n in ("Ada", "Helper 1", "Helper 2")]
        self.assertEqual(sorted(p.wait(60) for p in ps), [0, 3, 3])
        self.assertEqual(len(os.listdir(os.path.join(self.book, "Tasks"))), 1)

    def test_done_needs_a_test(self):
        self.start("Ada", "Check disk space")
        before = self.snapshot()
        for tested in ("", "not tested", "no"):
            self.assertEqual(self.finish("Ada", "Check disk space", tested=tested)[0], 2)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.finish("Ada", "Check disk space", status="paused", tested="")[0], 0)
        self.assertIn("Picked up again", self.start("Ada", "Check disk space")[1])

    def test_only_your_own_tasks(self):
        self.start("Ada", "Check disk space")
        before = self.snapshot()
        code, out = self.finish("Helper 1", "Check disk space")
        self.assertEqual(code, 2)
        self.assertIn("belongs to Ada", out)
        self.assertEqual(before, self.snapshot())

    def test_secrets_are_refused(self):
        key = "sk" + "-" + "test-9f8e7d6c5b4a39281706f5e4"          # made up; put together here so no scanner trips over this file
        card = " ".join(["4111", "1111", "1111", "1111"])             # the well-known test card number
        before = self.snapshot()
        for text in ("the value is " + key, "card " + card, "pass" + "word: Example-horse-9"):
            code, out = self.run_tool("knows", "Ada", "login", text, "--source", "test", "--checked", "no")
            self.assertEqual(code, 2, out)
            self.assertNotIn(text.split()[-1], out)
        self.assertEqual(before, self.snapshot())

    def test_nothing_outside_the_folder(self):
        outside = os.listdir(self.dir)
        self.assertEqual(self.start("../../x", "a job")[0], 2)
        self.run_tool("knows", "Ada", "../../x", "some text", "--source", "test", "--checked", "no")
        self.start("Ada", "../../x")
        self.assertEqual(self.run_tool("start", "Ada", "safe job", "--files", "none", "--project", "../../x")[0], 2)
        self.assertEqual(outside, os.listdir(self.dir))
        self.assertTrue(os.path.isfile(os.path.join(self.book, "Knowledge", "Ada", "x.md")))

    def test_links_are_refused(self):
        page, away = os.path.join(self.book, "Team", "Ada.md"), os.path.join(self.dir, "away.md")
        os.rename(page, away)
        os.symlink(away, page)
        self.assertEqual(self.start("Ada", "Water the plants")[0], 2)

    def test_next_waiting_knows_projects(self):
        self.assertEqual(self.run_tool("next", "Ada", "the attic")[0], 0)
        self.assertEqual(self.run_tool("waiting", "Ada", "the paint")[0], 0)
        page = open(os.path.join(self.book, "Team", "Ada.md")).read()
        self.assertIn("- Next: the attic", page)
        self.assertIn("the paint", page)
        self.assertEqual(self.run_tool("start", "Ada", "Paint the fence", "--files", "none")[0], 2)      # no project named
        open(os.path.join(self.book, "Projects", "Garden.md"), "w").write("# Garden\n")
        self.assertEqual(self.run_tool("start", "Ada", "Paint the garden fence", "--files", "none")[0], 0)

    def test_init_never_overwrites(self):
        before = self.snapshot()
        self.assertEqual(self.run_tool("init", "Somebody")[0], 2)
        self.assertEqual(before, self.snapshot())

    def test_no_notebook(self):
        self.env["TEAM_NOTEBOOK"] = os.path.join(self.dir, "nowhere")
        self.assertIn("There is no notebook here", self.run_tool("now")[1])


if __name__ == "__main__":
    unittest.main(warnings="ignore")
