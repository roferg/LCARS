"""Exercise suite startup and EXIT cleanup only in disposable directories."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


class TempSafety(unittest.TestCase):
    def new_dir(self, prefix):
        directory = Path(os.path.relpath(
            tempfile.mkdtemp(prefix=prefix, dir=os.environ["TMPDIR"])
        ))
        if prefix in ("normal.", "creation."):
            self.addCleanup(self.cleanup_ordinary_box, directory)
        return directory

    def cleanup_ordinary_box(self, directory):
        if not Path("tests/lib/temp.sh").is_file():
            return  # The new suite also runs over the unmodified baseline source.
        result = self.bash(
            'source "$TEMP_LIB" || exit; trap \'test_cleanup "$TARGET"\' EXIT',
            TARGET=str(directory),
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(directory.exists(), result.stdout)

    def bash(self, script, **env):
        return subprocess.run(
            ["python3", "tests/lib/cage.py", "12", "bash", "-c", script],
            env=dict(os.environ, TEMP_LIB="tests/lib/temp.sh", **env),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

    def test_bad_tmpdir_cannot_delete_suite_repository(self):
        evidence = self.new_dir("survival.")
        repo = evidence / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", "--no-hardlinks", ".", str(repo)], check=True
        )
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "--quiet", "--detach", "HEAD"], check=True
        )
        revision = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
        self.assertNotEqual(subprocess.run(
            ["git", "-C", str(repo), "symbolic-ref", "--quiet", "HEAD"],
            stdout=subprocess.PIPE,
        ).returncode, 0)
        print(f"nested lcars-eeh source: detached HEAD {revision} plus source overlay", flush=True)
        tracked = subprocess.check_output(["git", "ls-files", "-z"], text=True).split("\0")
        for name in filter(None, tracked + ["tests/lib/temp.sh", "tests/lib/temp_guard.py"]):
            source = Path(name)
            if source.is_file():
                target = repo / source
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target, follow_symlinks=False)
        sentinel = repo / "survival-marker"
        sentinel.write_text("must survive the suite's EXIT trap\n")
        env = dict(os.environ, TMPDIR="deliberately-missing-tmpdir")
        result = subprocess.run(
            ["python3", "tests/lib/cage.py", "40", "bash", "tests/lcars-eeh.test.sh"],
            cwd=repo,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        (evidence / "suite-output.txt").write_text(result.stdout)
        print(f"survival evidence: {evidence}; child status: {result.returncode}", flush=True)
        self.assertTrue(sentinel.is_file(), "suite deleted its own disposable repository")
        self.assertTrue((repo / ".git").is_dir(), "suite deleted its repository metadata")
        self.assertNotEqual(result.returncode, 0, "bad TMPDIR must abort the suite")
        self.assertNotIn("TIMED OUT", result.stdout)
        self.assertIn("TMPDIR", result.stdout, "failure must explain the likely cause")

    def test_exit_trap_refuses_unsafe_targets_before_invoking_rm(self):
        box = self.new_dir("refusals.")
        home = box / "home"
        home.mkdir()
        repo = box / "container" / "repo"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
        gitfile = box / "linked-worktree"
        gitfile.mkdir()
        (gitfile / ".git").write_text("gitdir: deliberately-unavailable\n")
        bare = box / "bare"
        subprocess.run(["git", "init", "--bare", "--quiet", str(bare)], check=True)
        regular = box / "file"
        regular.write_text("not a directory\n")
        link = box / "alias"
        link.symlink_to("container", target_is_directory=True)
        shim = box / "bin"
        shim.mkdir()
        rm = shim / "rm"
        rm.write_text(
            "#!/usr/bin/env python3\n"
            "import os\n"
            "from pathlib import Path\n"
            "Path(os.environ['RM_CALLED']).write_text('unsafe rm invoked')\n"
            "raise SystemExit(99)\n"
        )
        rm.chmod(0o755)
        called = box / "rm-called"
        targets = [
            "", Path.cwd().anchor, str(home), str(regular), str(box / "absent"),
            ".", str(repo), str(repo.parent), str(repo / ".git"), str(gitfile),
            str(bare), str(link), str(Path.cwd().parent),
        ]
        for target in targets:
            with self.subTest(target=target):
                result = self.bash(
                    'source "$TEMP_LIB" || exit; test_temp_dir TMPROOT "$BOX/owned.XXXXXX"; '
                    'TMPROOT="$TARGET"; trap \'test_cleanup "$TMPROOT" || exit 1\' EXIT',
                    TARGET=target,
                    BOX=str(box),
                    HOME=str(home.resolve()),
                    PATH=str(shim.resolve()) + os.pathsep + os.environ["PATH"],
                    RM_CALLED=str(called),
                )
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(called.exists(), "unsafe target reached rm")
                self.assertIn("refusing", result.stdout, result.stdout)
                self.assertTrue((repo / ".git").is_dir())
                self.assertTrue(regular.is_file())

    def test_normal_exit_removes_fixture_directory_and_preserves_status(self):
        for status in (0, 7):
            with self.subTest(status=status):
                box = self.new_dir("normal.")
                record = box / "allocated"
                result = self.bash(
                    'source "$TEMP_LIB" || exit; '
                    'test_temp_dir TMPROOT "$BOX/fixture.XXXXXX"; '
                    'printf "%s" "$TMPROOT" > "$RECORD"; '
                    'mkdir -p "$TMPROOT/nested"; : > "$TMPROOT/nested/file"; '
                    'trap \'test_cleanup "$TMPROOT"\' EXIT; exit "$STATUS"',
                    BOX=str(box), RECORD=str(record), STATUS=str(status),
                )
                self.assertEqual(result.returncode, status, result.stdout)
                self.assertFalse(Path(record.read_text()).exists(), result.stdout)

    def test_owned_fixture_cleanup_keeps_git_and_removes_ordinary_siblings(self):
        box = self.new_dir("fixtures.")
        record = box / "allocated"
        result = self.bash(
            'source "$TEMP_LIB" || exit; '
            'test_temp_dir TMPROOT "$BOX/fixture.XXXXXX"; '
            'printf "%s" "$TMPROOT" > "$RECORD"; '
            'mkdir -p "$TMPROOT/nested/repo/.git" "$TMPROOT/ordinary"; '
            ': > "$TMPROOT/nested/repo/.git/sentinel"; '
            ': > "$TMPROOT/nested/disposable"; : > "$TMPROOT/ordinary/file"; '
            'trap \'test_cleanup "$TMPROOT"\' EXIT',
            BOX=str(box), RECORD=str(record),
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        root = Path(record.read_text())
        self.assertTrue((root / "nested/repo/.git/sentinel").is_file(), result.stdout)
        self.assertFalse((root / "ordinary").exists(), result.stdout)
        self.assertFalse((root / "nested/disposable").exists(), result.stdout)
        self.assertIn("retained", result.stdout)

    def test_creation_failure_aborts_even_without_errexit(self):
        box = self.new_dir("creation.")
        shim = box / "bin"
        shim.mkdir()
        mktemp = shim / "mktemp"
        for body in ("exit 1", "exit 0", "printf nonexistent"):
            mktemp.write_text("#!/usr/bin/env bash\n" + body + "\n")
            mktemp.chmod(0o755)
            for creator in ("test_temp_dir", "test_temp_file"):
                with self.subTest(body=body, creator=creator):
                    result = self.bash(
                        'source "$TEMP_LIB" || exit; "$CREATOR" TMPROOT; echo continued',
                        CREATOR=creator,
                        PATH=str(shim.resolve()) + os.pathsep + os.environ["PATH"],
                    )
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn("TMPDIR", result.stdout)
                    self.assertNotIn("continued", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
