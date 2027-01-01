"""Each result of the runner, on a small project that turns grams into milligrams."""
import contextlib
import io
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from controls import CAUGHT, MISSED, NOT_RUN, OTHER, main, prove

DOSE = "def milligrams(grams):\n    return grams * 1000\n"
PYTHON = shlex.quote(sys.executable)
CHECK = (
    "from dose import milligrams\n"
    "dose = milligrams(0.02)\n"
    "assert 0 < dose <= 50, 'dose outside 0 to 50 mg'\n"
    "print('dose accepted')\n"
)
FAULT = """diff --git a/dose.py b/dose.py
--- a/dose.py
+++ b/dose.py
@@ -1,2 +1,2 @@
 def milligrams(grams):
-    return grams * 1000
+    return grams * {factor}
"""


class TestControls(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "dose.py").write_text(DOSE)
        (self.project / "check.py").write_text(CHECK)

    def control(self, factor="1000000", **changes):
        (self.root / "units.patch").write_text(FAULT.format(factor=factor))
        lines = {"check": f"{PYTHON} check.py", "fault": "units.patch",
                 "reason": "dose outside 0 to 50 mg", "origin": "an invented example", **changes}
        path = self.root / "units.control"
        path.write_text("".join(f"{key}: {value}\n" for key, value in lines.items() if value))
        return path

    def prove(self, **options):
        return prove(self.control(**options), self.project, timeout=20)

    def test_caught(self):
        self.assertEqual(self.prove(), (CAUGHT, "dose outside 0 to 50 mg"))

    def test_missed(self):
        result, _ = self.prove(factor="1001")
        self.assertEqual(result, MISSED)

    def test_failed_for_another_reason(self):
        result, detail = self.prove(factor="unknown")
        self.assertEqual(result, OTHER)
        self.assertIn("NameError", detail)

    def test_every_reason_must_appear(self):
        result, detail = self.prove(reason="dose outside 0 to 50 mg\nreason: 6 failed")
        self.assertEqual(result, OTHER)
        self.assertIn("6 failed", detail)

    def test_a_check_that_already_fails_proves_nothing(self):
        (self.project / "dose.py").write_text(DOSE.replace("1000", "1000000"))
        result, detail = self.prove()
        self.assertEqual(result, NOT_RUN)
        self.assertIn("does not pass without the fault", detail)

    def test_a_check_that_no_longer_exists_proves_nothing(self):
        for check in (f"{PYTHON} renamed.py", "no-such-program"):
            with self.subTest(check=check):
                self.assertEqual(self.prove(check=check)[0], NOT_RUN)

    def test_a_reason_that_is_always_printed_proves_nothing(self):
        result, detail = self.prove(reason="dose")
        self.assertEqual(result, NOT_RUN)
        self.assertIn("appears without the fault", detail)

    def test_a_fault_that_no_longer_fits_asks_to_be_renewed(self):
        (self.project / "dose.py").write_text("def milligrams(grams):\n    return 1000 * grams\n")
        result, detail = self.prove()
        self.assertEqual(result, NOT_RUN)
        self.assertIn("renew this control", detail)

    def test_a_check_that_hangs_is_not_a_proof(self):
        (self.project / "check.py").write_text(
            "from dose import milligrams\nimport time\ntime.sleep(60 if milligrams(1) > 1000 else 0)\n"
        )
        result, detail = prove(self.control(), self.project, timeout=3)
        self.assertEqual(result, OTHER)
        self.assertIn("no answer after 3 seconds", detail)

    def test_a_cache_from_the_clean_run_cannot_hide_the_fault(self):
        # Same length, same second: Python would take the old compiled file for the new one.
        self.assertEqual(self.prove(factor="9000")[0], CAUGHT)

    def test_the_project_is_left_alone(self):
        before = {path.name: path.read_text() for path in self.project.iterdir()}
        self.prove()
        self.assertEqual(before, {path.name: path.read_text() for path in self.project.iterdir()})

    def test_it_works_inside_a_git_repository_and_a_git_hook(self):
        # Inside another repository, `git apply` skips a patch made by `git diff` and reports success.
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        scratch = self.root / "scratch"
        scratch.mkdir()
        with patch.object(tempfile, "tempdir", str(scratch)), \
                patch.dict(os.environ, {"GIT_DIR": str(self.root / ".git")}):
            self.assertEqual(self.prove()[0], CAUGHT)

    def main(self, *controls):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            try:
                status = main([str(self.project), *map(str, controls)])
            except SystemExit as stop:
                status = stop.code
        return status, out.getvalue()

    def test_exit_status(self):
        self.assertEqual(self.main(self.control())[0], 0)
        self.assertEqual(self.main(self.control(factor="1001"))[0], 1)
        status, output = self.main(self.control(factor="1001"), self.control(factor="1001"))
        self.assertEqual(status, 1)
        self.assertIn("0 of 2 faults caught", output)

    def test_no_control_is_an_error(self):
        self.assertEqual(self.main()[0], 2)

    def test_unreadable_controls_are_errors(self):
        for changes, message in (
            ({"reason": ""}, "missing reason"),
            ({"origin": ""}, "missing origin"),
            ({"fault": "lost.patch"}, "no such fault"),
            ({"check": f"{PYTHON} check.py\ncheck: true"}, "check is given twice"),
            ({"check": f"{PYTHON} check.py\nresaon: typo"}, "cannot read"),
        ):
            with self.subTest(message=message):
                status, output = self.main(self.control(**changes))
                self.assertEqual(status, 2)
                self.assertIn(message, output)


if __name__ == "__main__":
    unittest.main()
