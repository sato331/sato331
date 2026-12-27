"""Daily job: refresh the numbers, redraw the cards and push if anything changed."""
import datetime as dt, os, subprocess, sys, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["data/history.json", "assets/dark.svg", "assets/light.svg"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(*args, ok=(0,)):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(["git", "-C", HERE, *args], capture_output=True, text=True, encoding="utf8",
                       creationflags=NO_WINDOW, env=env, timeout=120)
    if r.returncode not in ok:
        raise RuntimeError(f"git {args[0]}: {r.stderr.strip()}")
    return r


def main():
    import collect, render
    git("pull", "--rebase", "--autostash", "origin", "main")
    collect.main()
    render.main()
    git("add", *FILES)
    if git("diff", "--cached", "--quiet", ok=(0, 1)).returncode:
        git("commit", "-m", f"Update stats for {dt.date.today()}", "--", *FILES)
    git("push", "origin", "main")  # also sends a commit left over from a failed push
    print(dt.datetime.now().isoformat(timespec="seconds"), "ok")


if __name__ == "__main__":
    if sys.stdout is None or "--log" in sys.argv:
        sys.stdout = sys.stderr = open(os.path.join(HERE, "update.log"), "w", encoding="utf8")
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
