"""Run the standard-library release checks in a throwaway profile."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
SOURCE = (REPO.parent / "zw3d-native-modeling"
          if REPO.name == "public" and not (REPO / "SKILL.md").is_file() else REPO)


def main():
    if sys.version_info < (3, 11) or sys.maxsize <= 2**32:
        sys.exit("Use a trusted 64-bit Python 3.11+.")
    # Keep the fake profile outside the skill. Explicit configs inside it are
    # intentionally rejected. A source checkout can use the OS temp directory.
    scratch = None if SOURCE == REPO else REPO.parent
    with TemporaryDirectory(dir=scratch, prefix="z") as tmp:
        # The Windows runner may supply an 8.3 alias for its user profile.
        # Pass the actual new directory so link checks exercise the fixture.
        work = Path(tmp).resolve(strict=True)
        tmp = str(work)
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "LANG") if k in os.environ}
        env.update(HOME=str(work), USERPROFILE=str(work), TEMP=tmp, TMP=tmp, TMPDIR=tmp,
                   LOCALAPPDATA=str(work / "Local"), APPDATA=str(work / "Roaming"),
                   PATH=str(Path(sys.executable).parent), PYTHONDONTWRITEBYTECODE="1")
        tests = REPO / "tests"
        if not (tests / "test_package.py").is_file() or not (tests / "test_client_setup.py").is_file():
            sys.exit("Missing release or first-run tests.")
        python = [sys.executable, "-I", "-B", "-S", "-X", "utf8"]
        def check(*args):
            return subprocess.run([*python, *args], cwd=work, env=env,
                                  timeout=210, check=False).returncode
        status = check("-m", "unittest", "discover", "-s", str(tests), "-p", "test_*.py", "-v")
        if status:
            return status
        # Full-source CI must fail if the core suite was omitted from the checkout.
        scripts = SOURCE / "scripts"
        if not (scripts / "selftest.py").is_file() or not any(scripts.glob("test_*.py")):
            sys.exit("Missing core source tests. Use the complete repository, not the runtime ZIP.")
        print("Running all selftest.py and test_*.py cases without third-party packages.", flush=True)
        return check(str(scripts / "runtime_check.py"), "selftest.py", "-q")


if __name__ == "__main__":
    sys.exit(main())
