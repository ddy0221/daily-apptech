"""PC 예약 작업용: GitHub의 최신 내용을 받고, 자료를 모아 올린다.

- 자료 파일 두 개만 커밋한다. 충돌하면 강제로 덮어쓰지 않고 멈춘다.
- 결과는 pc_update.local.log에 남긴다. 이 파일은 GitHub에 올라가지 않는다.
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "pc_update.local.log"
FILES = ["site/data.json", "history.json"]
GIT = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "PYTHONIOENCODING": "utf-8"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(text):
    old = LOG.read_text(encoding="utf-8").splitlines()[-200:] if LOG.exists() else []
    old.append(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text.strip()}")
    LOG.write_text("\n".join(old) + "\n", encoding="utf-8")


def run(*args, check=True):
    p = subprocess.run(args, cwd=ROOT, env=ENV, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL,
                       capture_output=True, encoding="utf-8", errors="replace", timeout=240)
    if check and p.returncode:
        raise RuntimeError(f"{Path(args[0]).stem} {args[1]}: {(p.stderr or p.stdout).strip()[-400:]}")
    return p


def git(*args, check=True):
    return run(GIT, *args, check=check)


def restore():
    git("restore", "--staged", "--worktree", "--", *FILES)


def once():
    """올렸거나 올릴 것이 없으면 True, 그 사이 GitHub가 바뀌어 다시 해야 하면 False."""
    restore()  # 앞선 실행이 중간에 끊겨 남은 자료 파일만 되돌린다.
    git("pull", "--ff-only", "origin", "main")
    if git("rev-list", "origin/main..HEAD").stdout.strip():
        raise RuntimeError("아직 올리지 않은 커밋이 있어 멈춤")
    python = Path(sys.executable).with_name("python.exe" if os.name == "nt" else "python3")
    log(run(str(python), str(ROOT / "scripts" / "update.py")).stdout)
    if not git("status", "--porcelain", "--", *FILES).stdout.strip():
        return True
    git("commit", "-m", "자료 갱신", "--", *FILES)
    pushed = git("push", "origin", "main", check=False)
    if pushed.returncode == 0:
        log("올림")
        return True
    log("올리지 못함: " + pushed.stderr[-400:])
    git("reset", "--soft", "HEAD~1")  # 방금 만든 자료 커밋만 취소
    restore()
    return False


def main():
    try:
        if git("branch", "--show-current").stdout.strip() != "main":
            raise RuntimeError("main 브랜치가 아니라 멈춤")
        if once() or once():
            return 0
        log("실패: 두 번 시도했지만 올리지 못함")
    except Exception as e:
        log(f"실패: {e}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
