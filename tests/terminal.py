#!/usr/bin/env python3
"""Drives the built `up` through a real terminal: its questions and its keys.
Usage: python3 tests/terminal.py [path to up]. Every case runs at once, in about 15 seconds."""
import json, os, pty, re, select, shutil, signal, socket, subprocess, sys, tempfile, termios, time, traceback
from pathlib import Path

UP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "./up")
ROOT = Path(tempfile.mkdtemp(prefix="up-terminal."))


class Up:
    """`up` running in its own terminal."""

    all = []

    def __init__(self, dir, *args, path=None):
        self.out, self.code = "", None
        env = dict(os.environ, XDG_STATE_HOME=str(dir.parent / (dir.name + "-state")), NO_COLOR="1",
                   PATH=f"{dir.parent}/{dir.name}-bin:{path or os.environ['PATH']}")
        self.dir, self.env = dir, env
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            # A shell makes its `&` jobs ignore Ctrl-C, which `up` would inherit from this script.
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            os.chdir(dir)
            os.execve(UP, [UP, *args], env)
        Up.all.append(self)

    def expect(self, want, limit=12):
        """Waits for `want` in output not yet matched, and returns everything before it."""
        end = time.time() + limit
        while want not in self.out:
            if time.time() > end or not self.pump(0.1):
                raise AssertionError(f"never saw {want!r} in:\n{self.out[-600:]}")
        before, self.out = self.out.split(want, 1)
        return before

    def pump(self, wait):
        if not select.select([self.fd], [], [], wait)[0]:
            return True
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            return False
        self.out += data.decode(errors="replace").replace("\r\n", "\n")
        return bool(data)

    def quiet(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.pump(0.05)
        out, self.out = self.out, ""
        return out

    def run(self, *args, dir=None):
        """Another `up` command, from another terminal as it were."""
        r = subprocess.run([UP, *args], cwd=dir or self.dir, env=self.env, capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout + r.stderr

    def leave(self, key):
        self.type(key)
        self.expect("is still running. To stop it: up stop")
        assert self.end() == 0

    def type(self, keys):
        os.write(self.fd, keys.encode())

    def end(self, limit=12):
        end = time.time() + limit
        while time.time() < end:
            self.pump(0.05)
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                return os.waitstatus_to_exitcode(status)
        os.kill(self.pid, signal.SIGINT)
        raise AssertionError(f"up didn't end. It printed:\n{self.out[-600:]}")


def project(name, files, bin=None):
    dir = ROOT / name
    for path, text in files.items():
        (dir / path).parent.mkdir(parents=True, exist_ok=True)
        (dir / path).write_text(text)
    tools = ROOT / f"{name}-bin"
    tools.mkdir()
    for tool, text in (bin or {}).items():
        (tools / tool).write_text("#!/bin/sh\n" + text)
        (tools / tool).chmod(0o755)
    return dir


def toml(**runs):
    return "".join(f"[services.{n}]\nrun = {json.dumps(r)}\n" for n, r in runs.items())


def case_trust():
    dir = project("trust", {"up.toml": toml(x="touch ran; echo hi")})
    for answer in ("n\r", "\r", "\x04"):
        up = Up(dir)
        up.expect("first time running")
        up.expect("touch ran; echo hi")
        up.expect("[y/N]")
        up.type(answer)
        assert up.end() == 1 and not (dir / "ran").exists(), f"{answer!r} ran it"
    up = Up(dir)
    up.expect("[y/N]")
    up.type("maybe\r")
    up.expect("[y/N]")
    up.type("y\r")
    assert up.end() == 0 and (dir / "ran").exists()
    up = Up(dir)
    assert up.end() == 0 and "you trust" not in up.out, "asked twice"
    (dir / "up.toml").write_text(toml(x="echo changed"))
    up = Up(dir)
    up.expect("changed since you last ran it")
    up.type("n\r")
    assert up.end() == 1


def case_env():
    dir = project("env", {"up.toml": toml(x="echo hi"), ".env.example": "PORT=3000\nKEY=your-key-here\n"})
    up = Up(dir)
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("Create .env from it? [Y/n]")
    up.type("\r")
    up.expect("fill in KEY")
    assert up.end() == 0
    env = dir / ".env"
    assert env.read_text() == "PORT=3000\nKEY=\n" and env.stat().st_mode & 0o777 == 0o600
    env.write_text("PORT=1\n")
    up = Up(dir)
    up.expect("doesn't have KEY")
    assert up.end() == 0 and env.read_text() == "PORT=1\n", "changed an existing .env"

    dir = project("noenv", {"up.toml": toml(x="echo hi"), ".env.example": "A=1\n"})
    up = Up(dir)
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("[Y/n]")
    up.type("n\r")
    assert up.end() == 0 and not (dir / ".env").exists()
    up = Up(dir)
    assert up.end() == 0 and "Create" not in up.out, "asked again after no"


def case_install():
    npm = 'echo "npm $*" >> "$(dirname "$0")/log"\ncase $1 in install) [ -f fail ] && exit 1; mkdir node_modules;; run) echo served;; esac\n'
    package = json.dumps({"scripts": {"dev": "serve"}, "dependencies": {"a": "1"}})
    dir = project("install", {"package.json": package, "fail": ""}, {"npm": npm})
    log = ROOT / "install-bin" / "log"
    up = Up(dir)
    up.expect("npm install")
    up.expect("[y/N]")
    up.type("n\r")
    assert up.end() == 1 and not log.exists(), "ran npm before being trusted"
    up = Up(dir)
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("Run `npm install`? [Y/n]")
    up.type("n\r")
    assert up.end() == 1 and not log.exists()
    up = Up(dir)
    up.expect("[Y/n]")
    up.type("y\r")
    up.expect("failed")
    assert up.end() == 1 and log.read_text() == "npm install\n", "started after a failed install"
    (dir / "fail").unlink()
    up = Up(dir)
    up.expect("[Y/n]")
    up.type("y\r")
    up.expect("served")
    assert up.end() == 0


def case_install_ctrl_c():
    package = json.dumps({"scripts": {"dev": "serve"}, "dependencies": {"a": "1"}})
    dir = project("slow", {"package.json": package}, {"npm": 'echo "installing $$"\nsleep 30\n'})
    up = Up(dir, "-y")
    up.expect("installing ")
    npm = int(up.expect("\n"))
    up.type("\x03")
    up.end(5)
    time.sleep(0.3)
    try:
        os.kill(npm, 0)
    except ProcessLookupError:
        return
    raise AssertionError("the install kept running after Ctrl-C")


# Acts like Docker, and writes down what it was asked. The file `off` means its engine isn't running.
DOCKER = """here=$(dirname "$0"); echo "$*" >> "$here/log"
[ "$1" = compose ] && shift; [ "$1" = -f ] && shift 2
case $1 in
  config) [ -f "$here/config" ] || { echo "env file .env not found" >&2; exit 1; }; cat "$here/config" ;;
  ps) [ ! -f "$here/off" ] || exit 1; cat "$here/running" 2>/dev/null; true ;;
  up) [ ! -f "$here/slow" ] || { echo pulling; sleep 30; }; [ ! -f "$here/broken" ] ;;
  exec) echo x >> "$here/tries"; [ "$(wc -l < "$here/tries")" -ge 3 ] ;;
esac
"""


def docker_project(name, port, image="postgres:18"):
    dir = project(name, {"up.toml": toml(x="echo app-ran"),
                         "compose.yml": f"services:\n  db:\n    image: {image}\n  app:\n    build: .\n"},
                  {"docker": DOCKER, "open": 'rm -f "$(dirname "$0")/off"\n'})
    bin = ROOT / f"{name}-bin"
    (bin / "config").write_text(json.dumps({"services": {"db": {"ports": [{"target": 1, "published": str(port)}]}}}))
    return dir, bin


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def case_databases():
    dir, bin = docker_project("db", free_port())
    up = Up(dir)
    up.expect("start db with Docker (postgres:18)")
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("This project uses db (postgres:18). Start with Docker each time? [Y/n]")
    up.type("\r")
    up.expect("Ready: db")
    up.expect("app-ran")
    assert up.end() == 0
    log = (bin / "log").read_text()
    assert "compose up -d --no-deps --wait --wait-timeout 120 db\n" in log, log
    assert log.count("exec -T db") == 3 and log.endswith("compose stop db\n"), log
    assert not re.search(r"\b(down|rm)\b", log), log

    up = Up(dir)  # remembered
    up.expect("Ready: db")
    assert up.end() == 0 and "[Y/n]" not in up.out

    (bin / "log").unlink()
    (bin / "running").write_text("db\n")  # someone else started it, so it isn't ours to stop
    up = Up(dir)
    up.expect("app-ran")
    log = (bin / "log").read_text() if up.end() == 0 else ""
    assert log and " up " not in log and " stop " not in log, log


def case_databases_after_leaving():
    dir, bin = docker_project("dbleft", free_port())
    (dir / "up.toml").write_text(toml(x=loop("x")))
    up = Up(dir, "--yes")
    up.expect("x-tick")
    up.leave("q")
    assert " stop " not in (bin / "log").read_text(), "leaving stopped the database"
    assert up.run("stop")[0] == 0
    assert (bin / "log").read_text().endswith("compose stop db\n")


def case_databases_declined():
    dir, bin = docker_project("nodb", free_port())
    up = Up(dir)
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("[Y/n]")
    up.type("n\r")
    up.expect("app-ran")
    assert up.end() == 0
    up = Up(dir)
    up.expect("app-ran")
    assert up.end() == 0 and " up " not in (bin / "log").read_text()
    up = Up(dir, "--ask")
    up.expect("Start with Docker each time?")
    up.type("n\r")
    assert up.end() == 0


def case_databases_docker_off():
    dir, bin = docker_project("off", free_port(), "redis:8")
    (bin / "off").touch()
    up = Up(dir)
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("[Y/n]")
    up.type("y\r")
    if sys.platform == "darwin" and os.path.exists("/Applications/Docker.app"):
        up.expect("Docker isn't running. Open it? [Y/n]")
        up.type("n\r")
        up.expect("without its databases? [y/N]")
        up.type("\r")
        assert up.end() == 1 and " up " not in (bin / "log").read_text()
        up = Up(dir)
        up.expect("Open it? [Y/n]")
        up.type("y\r")
        up.expect("Ready: db")
        assert up.end() == 0
    else:
        up.expect("Docker isn't running")
        up.expect("[y/N]")
        up.type("\r")
        assert up.end() == 1


def case_databases_broken():
    dir, bin = docker_project("broken", free_port())
    (bin / "broken").touch()
    up = Up(dir, "--yes")
    up.expect("didn't start properly")
    assert up.end() == 1 and "app-ran" not in up.out
    assert (bin / "log").read_text().endswith("compose stop db\n")


def case_databases_ctrl_c():
    for when in ("slow", "tries"):  # while Docker starts them, then while waiting for an answer
        dir, bin = docker_project(f"cancel-{when}", free_port())
        if when == "slow":
            (bin / "slow").touch()
        else:
            (bin / "docker").write_text("#!/bin/sh\n" + DOCKER.replace('-ge 3 ]', '-ge 999 ]'))
        up = Up(dir, "--yes")
        up.expect("pulling" if when == "slow" else "Starting db")
        up.quiet(0.7)
        up.type("\x03")
        up.expect("stopping db")
        assert up.end(8) == 1 and "app-ran" not in up.out
        assert (bin / "log").read_text().endswith("compose stop db\n")


def case_databases_jobs():
    dir, bin = docker_project("jobs", free_port(), "redis:8\n  db-init:\n    image: redis:8")
    up = Up(dir, "--yes")
    up.expect("app-ran")
    assert up.end() == 0
    ups = [l for l in (bin / "log").read_text().splitlines() if " up " in l]
    assert [l.endswith(e) for l, e in zip(ups, (" 120 db", "--no-deps db-init"))] == [True, True], ups


def case_databases_unreadable():
    dir, bin = docker_project("unreadable", 1)
    (bin / "config").unlink()
    up = Up(dir, "--yes")
    up.expect("not starting db: env file .env not found")
    up.expect("app-ran")
    assert up.end() == 0


def case_databases_port_taken():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        dir, bin = docker_project("taken", s.getsockname()[1])
        up = Up(dir, "--yes")
        up.expect("already in use by")
        up.expect("app-ran")
        assert up.end() == 0 and " up " not in (bin / "log").read_text()


def case_missing_tool():
    dir = project("tool", {"go.mod": "", "main.go": "package main\n\nfunc main() {}\n"})
    # Some computers have Go in /usr/bin, so this offers everything there except Go.
    tools = ROOT / "no-go"
    tools.mkdir()
    for tool in [t for d in ("/usr/bin", "/bin") for t in Path(d).iterdir()]:
        if tool.name not in ("go", "brew") and not (tools / tool.name).is_symlink():
            (tools / tool.name).symlink_to(tool)
    up = Up(dir, "--yes", path=str(tools))
    up.expect("needs Go, which isn't installed")
    up.expect("https://go.dev/dl")
    assert up.end() == 1 and "starting" not in up.out


def case_corepack():
    corepack = """[ "$1 $2" = "enable --install-directory" ] || exit 1
printf '#!/bin/sh\\necho "pnpm $*"; [ "$1" = install ] && mkdir node_modules; exit 0\\n' > "$3/$4"; chmod +x "$3/$4"
"""
    package = json.dumps({"packageManager": "pnpm@10.0.0", "scripts": {"dev": "x"}, "dependencies": {"a": "1"}})
    dir = project("corepack", {"package.json": package}, {"corepack": corepack})
    up = Up(dir, path="/usr/bin:/bin")
    up.expect("[y/N]")
    up.type("y\r")
    up.expect("needs pnpm, which isn't installed. Get it with Node's Corepack")
    up.expect("[Y/n]")
    up.type("y\r")
    up.expect("Run `pnpm install`? [Y/n]")
    up.type("y\r")
    up.expect("pnpm run dev")
    assert up.end() == 0 and (ROOT / "corepack-state/up/bin/pnpm").exists()


def case_python_environment():
    # A package that can't be found, so the install fails without needing the network.
    dir = project("venv", {"app.py": "app = Flask(__name__)\n", "requirements.txt": "./nothing-here\n"})
    up = Up(dir, "--yes")
    up.expect("failed in", 40)
    assert up.end() == 1 and not (dir / ".venv").exists()
    (dir / "requirements.txt").write_text("")
    up = Up(dir, "--yes")
    up.expect("No module named flask", 40)
    up.run("stop")
    up.end()
    assert (dir / ".venv/bin/python").exists()


def loop(text):
    return f"echo {text}-start $$; while :; do echo {text}-tick; sleep 0.1; done"


def case_keys():
    dir = project("keys", {"up.toml": toml(api="echo http://localhost:4999/; " + loop("api"),
                                           web="echo http://localhost:4998/; " + loop("web"))},
                  {tool: 'echo "$1" > "$(dirname "$0")/opened"\n' for tool in ("open", "xdg-open")})
    up = Up(dir, "--yes")
    before = termios.tcgetattr(up.fd)[3]
    up.expect("keys: r restart")
    up.expect("web is at")
    assert not termios.tcgetattr(up.fd)[3] & termios.ECHO

    up.type("o")
    up.expect("opening http://localhost:4998/")
    opened = ROOT / "keys-bin/opened"
    end = time.time() + 10
    while time.time() < end and not (opened.exists() and opened.read_text()):
        up.quiet(0.1)
    assert opened.read_text() == "http://localhost:4998/\n"

    up.type("\x1b[A\x1bOq")  # arrow and function keys do nothing
    up.type("1")
    up.expect("showing only api")
    shown = up.quiet(1)
    assert "api-tick" in shown and "web-tick" not in shown, shown
    up.type("r")
    up.expect("restarting api")
    up.expect("api-start")
    assert "web" not in up.quiet(0.5)
    up.type("0")
    assert "web-tick" in up.expect("showing everything"), "hidden lines were lost"

    up.type("r")
    out = "".join(up.expect(f"{n}-start") + f"{n}-start" for n in ("api", "web")) + up.quiet(1)
    assert out.count("-start") == 2 and "Restarting in" not in out, out
    groups = [int(g) for g in re.findall(r"-start (\d+)", out)]
    up.leave("q")
    assert termios.tcgetattr(up.fd)[3] == before, "terminal settings weren't put back"
    assert all(alive(g) for g in groups), "leaving stopped something"
    assert up.run("stop") == (0, "Stopping keys... stopped.\n")
    assert not any(alive(g) for g in groups), "still running after up stop"


def alive(group):
    try:
        os.killpg(group, 0)
        return True
    except ProcessLookupError:
        return False


def start_loop(name):
    dir = project(name, {"up.toml": toml(x="echo http://localhost:4997/; " + loop("x"))})
    up = Up(dir, "-y")
    up.expect("x-start ")
    return dir, up, int(up.expect("\n"))


def case_leave_and_return():
    dir, up, group = start_loop("back")
    up.expect("x-tick")
    up.leave("\x03")
    assert alive(group)
    code, out = up.run("ps")
    assert code == 0 and "back, for " in out and "x   http://localhost:4997/".split()[1] in out, out
    code, out = up.run("-y")  # not in a terminal
    assert code == 1 and "already running" in out, out
    up = Up(dir)
    up.expect("back is already running")
    up.expect("x-tick")
    assert "x-start" not in up.quiet(0.5)
    os.close(up.fd)  # the window is closed
    time.sleep(0.5)
    assert alive(group), "closing the terminal stopped it"
    up = Up(dir)
    up.expect("x-tick")
    assert up.run("stop", "back", dir="/") == (0, "Stopping back... stopped.\n")
    up.expect("stopping")  # whoever is watching sees it end
    assert up.end() == 0 and not alive(group)
    assert up.run("stop") == (0, "Nothing is running.\n") and up.run("ps") == (0, "Nothing is running.\n")


def case_stop_by_name():
    dir, up, group = start_loop("named")
    up.leave("q")
    code, out = up.run("stop", dir="/")
    assert code == 1 and "Nothing is running here. Running: named" in out and alive(group), out
    code, out = up.run("stop", "other", dir="/")
    assert code == 1 and "other isn't running" in out and alive(group), out
    (dir / "sub").mkdir()
    assert up.run("stop", dir=dir / "sub")[0] == 0 and not alive(group)
    dir, up, group = start_loop("everything")
    up.leave("q")
    assert up.run("stop", "--all", dir="/")[0] == 0 and not alive(group)


def case_stale_record():
    """After a crash of `up` itself, its record must not get some other program stopped."""
    dir, up, group = start_loop("stale")
    up.leave("q")
    record = next((ROOT / "stale-state/up").glob("*.record"))
    lines = record.read_text().split("\n")
    os.kill(int(lines[1]), signal.SIGKILL)
    time.sleep(0.3)
    bystander = subprocess.Popen(["sleep", "30"])
    lines[1] = str(bystander.pid)
    record.write_text("\n".join(lines))
    try:
        assert up.run("ps") == (0, "Nothing is running.\n") and up.run("stop", "--all") == (0, "Nothing is running.\n")
        assert bystander.poll() is None, "stopped a program that isn't ours"
    finally:
        bystander.kill()
        if alive(group):
            os.killpg(group, signal.SIGKILL)


def case_foreground():
    dir = project("front", {"up.toml": toml(x=loop("x"))})
    up = Up(dir, "-y", "-f")
    up.expect("x-tick")
    other = Up(dir)
    other.expect("already running in another terminal")
    assert other.end() == 1
    assert up.run("stop") == (0, "Stopping front... stopped.\n") and up.end() == 0
    up = Up(dir, "-y", "-f")
    up.expect("x-tick")
    up.type("\x03")
    up.expect("stopping")
    assert up.end() == 0


def case_long_log(name="long", **tools):
    dir = project(name, {"up.toml": toml(x="i=0; while [ $i -lt 400 ]; do printf 'line-%s-%030000d\\n' $i 0; i=$((i+1)); done; echo all-done")}, tools)
    up = Up(dir, "-y")
    time.sleep(1.5)  # a slow terminal, so the log is replaced faster than it is shown
    out, end = bytearray(), time.time() + 40
    while b"all-done" not in out[-200:]:
        assert time.time() < end and select.select([up.fd], [], [], 20)[0], out[-200:]
        out += os.read(up.fd, 65536)
    seen = [int(n) for n in re.findall(rb"line-(\d+)-", out)]
    assert seen == sorted(set(seen)), "lines out of order or repeated"
    assert len(seen) == 400 or b"too fast to show" in out, f"{400 - len(seen)} lines lost without saying so"
    print("long_log: saw", len(seen), "of 400", file=sys.stderr)
    assert up.end() == 0
    logs = sorted((ROOT / f"{name}-state/up").glob("*.log*"))
    assert sum(l.stat().st_size for l in logs) < 11 << 20 and all(l.stat().st_mode & 0o77 == 0 for l in logs)


def case_long_log_slow_start():
    """Setting up the keyboard takes so long that the log is replaced meanwhile."""
    case_long_log("slowstart", stty='sleep 2\nexec /bin/stty "$@"\n')


def case_stubborn_restart():
    dir = project("stubborn", {"up.toml": toml(x="trap '' INT; " + loop("x"))})
    up = Up(dir, "-y")
    up.expect("x-tick")
    up.type("r")
    up.expect("restarting x")
    up.expect("x-start", 9)
    up.leave("q")
    assert up.run("stop")[0] == 0


def case_hidden_crash():
    dir = project("crash", {"up.toml": toml(a=loop("a"), b="sleep 1; echo the-reason; exit 3")})
    up = Up(dir, "-y", "--no-restart")
    up.expect("a-tick")
    up.type("1")
    up.expect("the-reason")
    up.expect("Not restarting")
    up.leave("q")
    assert "crashed" in up.run("ps")[1]
    assert up.run("stop")[0] == 0


def run(case):
    try:
        case()
        return f"ok   {case.__name__[5:]}"
    except Exception:
        for up in Up.all:  # don't leave anything running
            try:
                os.kill(up.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
        return f"FAIL {case.__name__[5:]}\n{traceback.format_exc()}"
    finally:
        for up in Up.all:
            up.run("stop", "--all", dir="/")


# Each case gets a process of its own, so they can run side by side.
if __name__ == "__main__":
    cases = [v for k, v in list(globals().items()) if k.startswith("case_")]
    logs = []
    for c in cases:
        r, w = os.pipe()
        if os.fork() == 0:
            os.write(w, run(c).encode())
            os._exit(0)
        os.close(w)
        logs.append(r)
    results = [os.fdopen(r).read() or "FAIL (crashed)" for r in logs]
    shutil.rmtree(ROOT)
    print("\n".join(results))
    sys.exit(any(not r.startswith("ok") for r in results))
