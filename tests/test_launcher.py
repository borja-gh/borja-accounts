import json
import os
import pty
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "run.sh"


@pytest.fixture
def launcher_env(tmp_path):
    project = tmp_path / "checkout with spaces"
    caller = tmp_path / "caller with spaces"
    bin_dir = tmp_path / "tools"
    home = tmp_path / "home with spaces"
    frontend = project / "frontend"
    for directory in (caller, bin_dir, home, frontend):
        directory.mkdir(parents=True, exist_ok=True)

    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    (project / "run.sh").write_text(LAUNCHER.read_text().replace("8001", str(port)))
    log_path = tmp_path / "launcher-commands.jsonl"
    pid_path = tmp_path / "server.pid"
    worker_pid_path = tmp_path / "worker.pid"
    fake_command = f"#!{sys.executable}\n" + """
import json
import os
import signal
import subprocess
import sys
import time

name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
entry = {
    "name": name,
    "args": args,
    "cwd": os.getcwd(),
    "database": os.environ.get("BORJA_ACCOUNTS_DB"),
    "uv_environment": os.environ.get("UV_PROJECT_ENVIRONMENT"),
}
with open(os.environ["FAKE_COMMAND_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(entry) + "\\n")

if name == "node":
    sys.exit(int(os.environ.get("FAKE_NODE_STATUS", "0")))

if name == "dirname":
    print(os.path.dirname(args[0]))
    sys.exit(0)

if name == "uname":
    print("Darwin")
    sys.exit(0)

if name == "python" and args[-1:] == ["--prepare-homebrew"]:
    sys.exit(int(os.environ["FAKE_PREPARE_EXIT"]))

if name == "python" or (name == "uv" and args[:2] == ["run", "--frozen"]):
    if name == "python" and os.environ.get("FAKE_FUNNEL_EXIT"):
        sys.exit(int(os.environ["FAKE_FUNNEL_EXIT"]))
    if os.environ.get("FAKE_SERVER_MODE") == "block":
        suffix = ".funnel" if name == "python" else ""
        with open(os.environ["FAKE_SERVER_PID"] + suffix, "w", encoding="utf-8") as pid_file:
            pid_file.write(str(os.getpid()))
        server_code = "import subprocess,sys,time; child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(300)']); open(sys.argv[1],'w').write(str(child.pid)); time.sleep(300)"
        server = subprocess.Popen([sys.executable, "-c", server_code, os.environ["FAKE_WORKER_PID"] + suffix])
        try:
            server.wait()
        except KeyboardInterrupt:
            server.wait(timeout=3)
            sys.exit(130)

sys.exit(0)
"""
    for name in ("uv", "node", "npm", "open", "xdg-open", "curl", "dirname", "uname"):
        executable = bin_dir / name
        executable.write_text(fake_command, encoding="utf-8")
        executable.chmod(0o755)

    for name in ("mktemp", "mkfifo", "rm", "rmdir"):
        (bin_dir / name).symlink_to(shutil.which(name))

    python = tmp_path / "venv outside repo" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(fake_command, encoding="utf-8")
    python.chmod(0o755)

    env = os.environ.copy()
    env.update(
        {
            "PATH": str(bin_dir),
            "HOME": str(home),
            "FAKE_COMMAND_LOG": str(log_path),
            "FAKE_SERVER_PID": str(pid_path),
            "FAKE_WORKER_PID": str(worker_pid_path),
            "UV_PROJECT_ENVIRONMENT": str(tmp_path / "venv outside repo"),
            "BORJA_ACCOUNTS_DB": str(tmp_path / "synthetic.sqlite3"),
            "ACCOUNTS_OPEN_BROWSER": "0",
        }
    )

    return {
        "env": env,
        "project": project,
        "caller": caller,
        "log": log_path,
        "pid": pid_path,
        "worker_pid": worker_pid_path,
        "tmp": tmp_path,
        "port": port,
    }


def run_launcher(launcher_env, *, env=None, stdin=subprocess.DEVNULL, timeout=15):
    merged_env = launcher_env["env"].copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        ["/bin/bash", str(launcher_env["project"] / "run.sh")],
        cwd=launcher_env["caller"],
        env=merged_env,
        stdin=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def command_log(launcher_env):
    if not launcher_env["log"].exists():
        return []
    return [json.loads(line) for line in launcher_env["log"].read_text().splitlines()]


def process_is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(
        ["/bin/ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return bool(state and not state.startswith("Z"))


def test_basic_startup_uses_lockfiles_and_keeps_state_outside_checkout(launcher_env):
    result = run_launcher(launcher_env)

    assert result.returncode == 0, result.stderr
    calls = command_log(launcher_env)
    tool_calls = [call for call in calls if call["name"] not in {"dirname", "node", "curl"}]
    assert [(call["name"], call["args"]) for call in tool_calls] == [
        ("uv", ["sync", "--frozen", "--python", "3.13"]),
        ("npm", ["ci"]),
        ("npm", ["run", "build"]),
        ("uv", ["run", "--frozen", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(launcher_env["port"])]),
    ]
    assert [call["args"] for call in calls if call["name"] == "node"]
    assert all(call["database"] == str(launcher_env["tmp"] / "synthetic.sqlite3") for call in calls)
    assert tool_calls[0]["uv_environment"] == str(launcher_env["tmp"] / "venv outside repo")
    assert tool_calls[0]["cwd"] == str(launcher_env["project"])
    assert tool_calls[1]["cwd"] == str(launcher_env["project"] / "frontend")
    assert tool_calls[2]["cwd"] == str(launcher_env["project"] / "frontend")
    assert tool_calls[3]["cwd"] == str(launcher_env["project"])


def test_unsupported_node_stops_before_installation(launcher_env):
    result = run_launcher(launcher_env, env={"FAKE_NODE_STATUS": "1"})

    assert result.returncode == 1
    assert "Node.js" in result.stderr
    assert [call["name"] for call in command_log(launcher_env) if call["name"] != "dirname"] == ["node"]


def test_browser_opt_out_does_not_invoke_openers(launcher_env):
    result = run_launcher(launcher_env, env={"ACCOUNTS_OPEN_BROWSER": "0"})

    assert result.returncode == 0, result.stderr
    assert not {"open", "xdg-open"}.intersection(call["name"] for call in command_log(launcher_env))


def test_headless_startup_without_browser_openers_is_nonfatal(launcher_env):
    for opener in ("open", "xdg-open"):
        (launcher_env["tmp"] / "tools" / opener).unlink()
    env = launcher_env["env"].copy()
    env["PATH"] = str(launcher_env["tmp"] / "tools")
    env["ACCOUNTS_OPEN_BROWSER"] = "1"
    result = run_launcher(launcher_env, env=env)

    assert result.returncode == 0, result.stderr


def test_occupied_loopback_port_fails_before_dependency_or_server_commands(launcher_env):
    listener = socket.socket()
    try:
        listener.bind(("127.0.0.1", launcher_env["port"]))
    except OSError:
        listener.close()
        pytest.skip("El puerto temporal ya está ocupado; no se modifica el listener existente")
    listener.listen()
    try:
        result = run_launcher(launcher_env)
        assert result.returncode == 1
        assert str(launcher_env["port"]) in result.stderr
        assert [call["name"] for call in command_log(launcher_env) if call["name"] != "dirname"] == ["node"]
        assert listener.fileno() >= 0
        listener.settimeout(0.1)
        connection, _ = listener.accept()
        connection.close()
    finally:
        listener.close()


@pytest.mark.parametrize("stop_signal, expected_code", [
    (signal.SIGINT, 130), (signal.SIGHUP, 129),
])
def test_stop_signal_stops_and_waits_for_server_child(launcher_env, stop_signal, expected_code):
    env = launcher_env["env"].copy()
    env["FAKE_SERVER_MODE"] = "block"
    process = subprocess.Popen(
        ["/bin/bash", str(launcher_env["project"] / "run.sh")],
        cwd=launcher_env["caller"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    deadline = time.monotonic() + 10
    while (not launcher_env["pid"].exists() or not launcher_env["worker_pid"].exists()) and time.monotonic() < deadline:
        if process.poll() is not None:
            break
        time.sleep(0.05)
    assert launcher_env["pid"].exists(), "fake server was not started"
    server_pid = int(launcher_env["pid"].read_text())
    worker_pid = int(launcher_env["worker_pid"].read_text())

    try:
        os.kill(process.pid, stop_signal)
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == expected_code, f"stdout={stdout} stderr={stderr}"
        deadline = time.monotonic() + 3
        while (process_is_running(server_pid) or process_is_running(worker_pid)) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not process_is_running(server_pid), "server process remains after stop signal"
        assert not process_is_running(worker_pid), "server worker remains after stop signal"
    finally:
        for pid in (server_pid, worker_pid):
            if process_is_running(pid):
                os.kill(pid, signal.SIGTERM)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=3)


@pytest.mark.parametrize("answer, publishes, helper_failure, prepare_exit", [
    (b"\n", False, False, None), (b"n\n", False, False, None), (b"\x04", False, False, None),
    (b"s\n", True, False, None), (b"s\n", False, True, None),
    (b"\n", False, False, "0"), (b"s\n", True, False, "0"), (b"s\n", False, False, "1"),
])
def test_funnel_requires_explicit_tty_opt_in_and_is_cleaned_up(
    launcher_env, answer, publishes, helper_failure, prepare_exit,
):
    env = launcher_env["env"].copy()
    env["FAKE_SERVER_MODE"] = "block"
    if helper_failure:
        env["FAKE_FUNNEL_EXIT"] = "77"
    if prepare_exit is not None:
        env["FAKE_PREPARE_EXIT"] = prepare_exit
        bin_dir = Path(env["PATH"])
        (bin_dir / "brew").symlink_to(bin_dir / "node")
    master, slave = pty.openpty()
    process = subprocess.Popen(
        ["/bin/bash", str(launcher_env["project"] / "run.sh")],
        cwd=launcher_env["caller"], env=env, stdin=slave,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    os.close(slave)
    output = b""
    try:
        deadline = time.monotonic() + 10
        while b"[s/N]" not in output and time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.1)[0]:
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    break
                output += chunk
        assert b"[s/N]" in output
        calls = command_log(launcher_env)
        assert any(call["name"] == "curl" for call in calls)
        assert not any("scripts/agent_funnel.py" in call["args"] for call in calls)
        os.write(master, answer)
        helper_pid = Path(str(launcher_env["pid"]) + ".funnel")
        helper_worker = Path(str(launcher_env["worker_pid"]) + ".funnel")
        deadline = time.monotonic() + (5 if publishes else 0.3)
        while time.monotonic() < deadline:
            if publishes and helper_pid.exists() and helper_worker.exists():
                break
            time.sleep(0.05)
        assert helper_pid.exists() == publishes
        helper_calls = [call["args"][1] for call in command_log(launcher_env) if "scripts/agent_funnel.py" in call["args"]]
        expected = ["--prepare-homebrew"] if prepare_exit is not None and answer == b"s\n" else []
        if publishes or helper_failure:
            expected.append("--launcher-pid")
        assert helper_calls == expected
        assert process.poll() is None
        os.kill(process.pid, signal.SIGTERM)
        rest, stderr = process.communicate(timeout=10)
        assert process.returncode == 143, stderr
        assert (output + rest).count(b"[s/N]") == 1
        pid_files = [launcher_env["pid"], launcher_env["worker_pid"]]
        if publishes:
            pid_files += [helper_pid, helper_worker]
        for pid_file in pid_files:
            pid = int(pid_file.read_text())
            deadline = time.monotonic() + 3
            while process_is_running(pid) and time.monotonic() < deadline:
                time.sleep(0.05)
            assert not process_is_running(pid)
    finally:
        os.close(master)
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            process.communicate(timeout=10)


def test_piped_yes_does_not_opt_in_without_tty(launcher_env):
    result = subprocess.run(
        ["/bin/bash", str(launcher_env["project"] / "run.sh")],
        cwd=launcher_env["caller"], env=launcher_env["env"],
        input="s\n", capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "[s/N]" not in result.stdout
    assert not any("scripts/agent_funnel.py" in call["args"] for call in command_log(launcher_env))


@pytest.mark.parametrize("database", [None, "data with spaces/synthetic.sqlite3"])
def test_database_path_is_exported_once_for_all_servers(launcher_env, database):
    if database is None:
        launcher_env["env"].pop("BORJA_ACCOUNTS_DB")
        expected = launcher_env["project"] / "accounts.db"
    else:
        launcher_env["env"]["BORJA_ACCOUNTS_DB"] = database
        expected = launcher_env["project"] / database
    result = run_launcher(launcher_env)
    assert result.returncode == 0, result.stderr
    assert all(call["database"] == str(expected) for call in command_log(launcher_env) if call["name"] == "uv")
