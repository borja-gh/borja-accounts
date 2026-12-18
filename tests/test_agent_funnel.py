import fcntl
import importlib.util
import io
import json
import os
import pty
import select
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path
from urllib.error import URLError

import pytest

from test_launcher import command_log, launcher_env, process_is_running


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("agent_funnel", ROOT / "scripts/agent_funnel.py")
funnel = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(funnel)
HOSTNAME = "synthetic.example.ts.net"
SCHEMA = {"openapi": "3.1.0", "paths": {"/api/v1/accounts": {}}}
PORT_CAPABILITY = "https://tailscale.com/cap/funnel-ports?ports=443,8443,10000"


def node_status():
    return {
        "BackendState": "Running",
        "Self": {
            "Online": True, "DNSName": HOSTNAME + ".",
            "CapMap": {"https": [], "funnel": [], PORT_CAPABILITY: []},
        },
        "CurrentTailnet": {"MagicDNSEnabled": True},
        "CertDomains": [HOSTNAME],
    }


@pytest.mark.parametrize(("backend", "operator", "actions"), [
    ("Running", True, []),
    ("Running", False, ["set"]),
    ("Stopped", False, ["up", "set"]),
    ("NeedsLogin", False, ["up", "set"]),
    (None, False, ["services", "up", "set"]),
])
def test_homebrew_preparation_runs_only_required_sudo_commands(tmp_path, monkeypatch, backend, operator, actions):
    brew = str(tmp_path / "bin" / "brew")
    cli = str(tmp_path / "bin" / "tailscale")
    username = funnel.pwd.getpwuid(os.getuid()).pw_name
    privileged = []
    status = node_status()
    status["BackendState"] = backend

    def run(args, **_):
        if args == [brew, "--prefix", "--installed", "tailscale"]:
            return subprocess.CompletedProcess(args, 0, str(tmp_path))
        if args == [cli, "version"]:
            return subprocess.CompletedProcess(args, 0, "1.106.6")
        if args == [cli, "status", "--json"]:
            if status["BackendState"] is None:
                raise subprocess.CalledProcessError(
                    1, args, stderr="failed to connect to local Tailscale service; is Tailscale running?",
                )
            return subprocess.CompletedProcess(args, 0, json.dumps(status))
        if args == [cli, "debug", "prefs"]:
            return subprocess.CompletedProcess(args, 0, json.dumps({"OperatorUser": username if operator else ""}))
        privileged.append(args)
        if args == ["sudo", brew, "services", "start", "tailscale"]:
            status["BackendState"] = "NeedsLogin"
        elif args == ["sudo", cli, "up", "--timeout=2m"]:
            status["BackendState"] = "Running"
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(funnel.shutil, "which", {"brew": brew, "tailscale": cli}.get)
    monkeypatch.setattr(funnel.subprocess, "run", run)
    funnel.prepare_homebrew()
    expected = {
        "services": ["sudo", brew, "services", "start", "tailscale"],
        "up": ["sudo", cli, "up", "--timeout=2m"],
        "set": ["sudo", cli, "set", f"--operator={username}"],
    }
    assert privileged == [expected[action] for action in actions]


@pytest.mark.parametrize("ports", ["443", "80,443,8443", "440-450", "443-443", "0-65535", "80%2C443%2C8443"])
@pytest.mark.parametrize("representation", ["CapMap", "Capabilities", "both"])
def test_funnel_port_lists_and_ranges_accept_443_in_both_representations(ports, representation):
    status = node_status()
    capability = "https://tailscale.com/cap/funnel-ports?ports=" + ports
    if representation == "Capabilities":
        status["Self"].pop("CapMap")
        status["Self"]["Capabilities"] = ["https", "funnel", capability]
    elif representation == "both":
        status["Self"]["CapMap"] = {"https": [], "funnel": []}
        status["Self"]["Capabilities"] = [capability]
    else:
        status["Self"]["CapMap"] = {"https": [], "funnel": [], capability: []}
    assert funnel.check_node(status) == HOSTNAME


@pytest.mark.parametrize("capability", [
    None,
    "https://tailscale.com/cap/funnel-ports",
    "https://tailscale.com/cap/funnel-ports?ports=8443,10000",
    "https://tailscale.com/cap/funnel-ports?ports=444-450",
    "https://tailscale.com/cap/funnel-ports?ports=4430",
    "https://tailscale.com/cap/funnel-ports?ports=450-440",
    "https://tailscale.com/cap/funnel-ports?ports=0-65536",
    "https://tailscale.com/cap/funnel-ports?ports=not-a-port",
    "https://tailscale.com/cap/funnel-ports?ports=",
    "https://tailscale.com/cap/funnel-ports?other=443",
    "https://tailscale.com/cap/funnel-ports?ports=443#other",
    "https://tailscale.com/cap/funnel-ports-unrelated?ports=443",
])
def test_excluded_or_ungranted_public_port_is_rejected(capability):
    status = node_status()
    status["Self"]["CapMap"].pop(PORT_CAPABILITY)
    if capability is not None:
        status["Self"]["CapMap"][capability] = []
    with pytest.raises(ValueError, match="443"):
        funnel.check_node(status)


@pytest.mark.parametrize("tailnet", [None, {}, {"MagicDNSEnabled": True}, {"MagicDNSEnabled": None}])
@pytest.mark.parametrize("domains", [None, [HOSTNAME], [HOSTNAME.upper() + "."], ["other.example.ts.net", HOSTNAME], ["*.example.ts.net"]])
def test_optional_metadata_and_applicable_certificate_domains_do_not_block_valid_nodes(tailnet, domains):
    status = node_status()
    status["CurrentTailnet"] = tailnet
    status["CertDomains"] = domains
    assert funnel.check_node(status) == HOSTNAME


def test_omitted_optional_metadata_and_dns_case_are_supported():
    status = node_status()
    status.pop("CurrentTailnet")
    status.pop("CertDomains")
    status["Self"]["DNSName"] = HOSTNAME.upper() + "."
    assert funnel.check_node(status) == HOSTNAME.upper()


@pytest.mark.parametrize("domains", [[], ["other.example.ts.net"], ["*.ts.net"], ["*." + HOSTNAME]])
def test_no_applicable_certificate_domain_is_rejected(domains):
    status = node_status()
    status["CertDomains"] = domains
    with pytest.raises(ValueError, match="certificado HTTPS"):
        funnel.check_node(status)


def test_magicdns_disabled_is_not_inferred_from_the_suffix():
    status = node_status()
    status["CurrentTailnet"] = {"MagicDNSEnabled": False, "MagicDNSSuffix": "example.ts.net"}
    with pytest.raises(ValueError, match="MagicDNS"):
        funnel.check_node(status)


def public_config(target="http://127.0.0.1:8002"):
    return {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {HOSTNAME + ":443": {"Handlers": {"/": {"Proxy": target}}}},
        "AllowFunnel": {HOSTNAME + ":443": True},
    }


@pytest.mark.parametrize("config", [
    {"TCP": {"443": {"HTTPS": True}}},
    {"TCP": {"443": {"TCPForward": "127.0.0.1:9000"}}},
    {"Web": {HOSTNAME + ":443": {"Handlers": {"/other": {}}}}},
    {"AllowFunnel": {HOSTNAME + ":443": False}},
    {"Foreground": {"someone-else": public_config()}},
])
def test_existing_public_listener_is_a_conflict(config):
    assert funnel.has_listener(config)


def test_other_ports_are_not_conflicts():
    assert not funnel.has_listener({"TCP": {"8443": {"HTTPS": True}}})


def test_only_new_exact_foreground_api_session_is_verified():
    config = {"Foreground": {"owned": public_config()}}
    assert funnel.session_active(config, {}, HOSTNAME)
    assert not funnel.session_active(config, config, HOSTNAME)
    assert not funnel.session_active(public_config(), {}, HOSTNAME)
    assert not funnel.session_active({"Foreground": {"owned": public_config("http://127.0.0.1:8001")}}, {}, HOSTNAME)
    config["Foreground"]["owned"]["Web"][HOSTNAME + ":443"]["Handlers"]["/admin"] = {"Text": "other"}
    assert not funnel.session_active(config, {}, HOSTNAME)


@pytest.fixture
def session(tmp_path, monkeypatch):
    tools = tmp_path / "tools with spaces"
    tools.mkdir()
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"TCP": {"8443": {"HTTPS": True}}}))
    status_path = tmp_path / "node-status.json"
    status_path.write_text(json.dumps(node_status()))
    ready = tmp_path / "api-listener-ready"
    verified = tmp_path / "https-verified"
    log = tmp_path / "commands.jsonl"
    shim = f"#!{sys.executable}\n" + '''
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

args = sys.argv[1:]
name = Path(sys.argv[0]).name
with open(os.environ["SHIM_LOG"], "a") as log:
    log.write(json.dumps({"name": name, "args": args, "pid": os.getpid(), "db": os.environ["BORJA_ACCOUNTS_DB"]}) + "\\n")
state = Path(os.environ["SHIM_STATE"])
mode = os.environ.get("SHIM_MODE", "ok")
if name == "uv":
    if mode == "api-exit":
        sys.exit(1)
    ready = Path(os.environ["SHIM_API_READY"])
    def cleanup_api(*_):
        ready.unlink(missing_ok=True)
        sys.exit(0)
    signal.signal(signal.SIGTERM, cleanup_api)
    if mode != "api-unready":
        ready.write_text(str(os.getpid()))
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    time.sleep(60)
elif args == ["version"]:
    print(os.environ.get("SHIM_VERSION", "1.106.5"))
elif args == ["status", "--json"]:
    status = json.loads(Path(os.environ["SHIM_STATUS"]).read_text())
    if mode == "login":
        status["BackendState"] = "NeedsLogin"
    if mode == "disabled":
        status["Self"]["CapMap"] = {}
    print(json.dumps(status))
elif args in (["serve", "status", "--json"], ["funnel", "status", "--json"]):
    print(state.read_text())
elif args == ["funnel", "--https=443", "http://127.0.0.1:8002"]:
    if mode == "activation":
        print("Funnel requires activation")
        sys.exit(0)
    previous = json.loads(state.read_text())
    config = json.loads(state.read_text())
    config.setdefault("Foreground", {})["owned"] = json.loads(os.environ["SHIM_CONFIG"])
    def write_state(value):
        pending = state.with_suffix(".pending")
        pending.write_text(json.dumps(value))
        pending.replace(state)
    def cleanup(*_):
        write_state(previous)
        sys.exit(0)
    signal.signal(signal.SIGTERM, cleanup)
    write_state(config)
    if mode == "api-dies":
        calls = [json.loads(line) for line in Path(os.environ["SHIM_LOG"]).read_text().splitlines()]
        os.kill(next(call["pid"] for call in calls if call["name"] == "uv"), signal.SIGTERM)
    if mode == "ok":
        deadline = time.monotonic() + 10
        while not Path(os.environ["SHIM_VERIFIED"]).exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.1)
    else:
        time.sleep(60 if mode in ("hold", "hold-verifying") else 0.7)
    cleanup()
else:
    sys.exit(99)
'''
    for name in ("uv", "tailscale"):
        executable = tools / name
        executable.write_text(shim)
        executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setenv("SHIM_LOG", str(log))
    monkeypatch.setenv("SHIM_STATE", str(state))
    monkeypatch.setenv("SHIM_STATUS", str(status_path))
    monkeypatch.setenv("SHIM_API_READY", str(ready))
    monkeypatch.setenv("SHIM_VERIFIED", str(verified))
    monkeypatch.setenv("SHIM_CONFIG", json.dumps(public_config()))
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "synthetic.sqlite3"))
    monkeypatch.setattr(funnel.signal, "signal", lambda *_: None)
    requests = []

    def open_schema(url, timeout):
        requests.append(url)
        with log.open("a") as events:
            events.write(json.dumps({"name": "http", "args": [url], "db": os.environ["BORJA_ACCOUNTS_DB"]}) + "\n")
        if not ready.exists():
            raise URLError("the simulated API has not opened its listener")
        if os.environ.get("SHIM_MODE") in ("public-unready", "hold-verifying") and url.startswith("https:"):
            raise URLError("not reachable")
        result = {"openapi": "3.1.0", "paths": {}} if os.environ.get("SHIM_MODE") == "mismatch" and url.startswith("https:") else SCHEMA
        if url.startswith("https:") and result == SCHEMA:
            verified.touch()
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(funnel.HTTP, "open", open_schema)

    def calls():
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    yield {"tools": tools, "state": state, "status": status_path, "ready": ready,
           "calls": calls, "requests": requests}
    for call in calls():
        if call["name"] == "uv" or call["args"][:2] == ["funnel", "--https=443"]:
            try:
                os.killpg(call["pid"], signal.SIGKILL)
            except ProcessLookupError:
                pass


def run_session(session, monkeypatch, capsys, mode="ok"):
    monkeypatch.setenv("SHIM_MODE", mode)
    funnel.main()
    return capsys.readouterr()


def test_opt_in_publishes_only_api_after_readiness_and_preserves_other_config(session, monkeypatch, capsys):
    original = json.loads(session["state"].read_text())
    output = run_session(session, monkeypatch, capsys)
    calls = session["calls"]()
    assert [call["args"] for call in calls if call["name"] == "uv"] == [[
        "run", "--frozen", "uvicorn", "app.agent_api_server:app", "--host", "127.0.0.1", "--port", "8002",
    ]]
    mutations = [call for call in calls if call["args"][:2] == ["funnel", "--https=443"]]
    assert len(mutations) == 1
    assert mutations[0]["args"] == ["funnel", "--https=443", "http://127.0.0.1:8002"]
    assert next(index for index, call in enumerate(calls) if call["name"] == "http") < calls.index(mutations[0])
    assert "8001" not in json.dumps(calls)
    assert all(call["db"].endswith("synthetic.sqlite3") for call in calls)
    assert session["requests"][0] == "http://127.0.0.1:8002/api/v1/openapi.json"
    assert "https://synthetic.example.ts.net/api/v1/openapi.json" in session["requests"]
    assert "API de agentes publicada:" in output.out
    assert json.loads(session["state"].read_text()) == original


@pytest.mark.parametrize("mode", ["login", "disabled"])
def test_missing_tailnet_prerequisites_never_launches_api_or_funnel(session, monkeypatch, capsys, mode):
    output = run_session(session, monkeypatch, capsys, mode)
    assert all(call["name"] == "tailscale" for call in session["calls"]())
    assert not any(call["args"][0] == "funnel" for call in session["calls"]())
    assert "No se publica" in output.err


@pytest.mark.parametrize("missing", ["port", "port-attribute", "magicdns", "certificate"])
def test_confirmed_missing_prerequisite_stops_before_api_or_funnel(session, monkeypatch, capsys, missing):
    status = node_status()
    if missing.startswith("port"):
        status["Self"]["CapMap"].pop(PORT_CAPABILITY)
        if missing == "port":
            status["Self"]["CapMap"]["https://tailscale.com/cap/funnel-ports?ports=8443"] = []
    elif missing == "magicdns":
        status["CurrentTailnet"]["MagicDNSEnabled"] = False
    else:
        status["CertDomains"] = ["other.example.ts.net"]
    session["status"].write_text(json.dumps(status))
    output = run_session(session, monkeypatch, capsys)
    assert [call["args"] for call in session["calls"]()] == [["version"], ["status", "--json"]]
    assert "No se publica" in output.err
    assert "API de agentes y Funnel detenidos" in output.out


def test_prerequisite_revoked_during_api_start_prevents_funnel(session, monkeypatch, capsys):
    original_wait = funnel.wait_api

    def api_ready(api, check_running):
        schema = original_wait(api, check_running)
        status = node_status()
        status["CurrentTailnet"]["MagicDNSEnabled"] = False
        session["status"].write_text(json.dumps(status))
        return schema

    monkeypatch.setattr(funnel, "wait_api", api_ready)
    output = run_session(session, monkeypatch, capsys)
    assert "MagicDNS" in output.err
    assert any(call["name"] == "uv" for call in session["calls"]())
    assert not any(call["args"][0] == "funnel" for call in session["calls"]())
    assert not session["ready"].exists()


def test_missing_cli_leaves_local_product_running(session, monkeypatch, capsys):
    (session["tools"] / "tailscale").unlink()
    output = run_session(session, monkeypatch, capsys)
    assert session["calls"]() == []
    assert "Falta la CLI" in output.err
    assert "API de agentes y Funnel detenidos" in output.out


def test_legacy_cli_never_launches_api_or_funnel(session, monkeypatch, capsys):
    monkeypatch.setenv("SHIM_VERSION", "1.50.0")
    output = run_session(session, monkeypatch, capsys)
    assert len(session["calls"]()) == 1
    assert "1.52" in output.err


@pytest.mark.parametrize("foreground", [False, True])
def test_listener_conflict_preserves_configuration_without_launching_processes(session, monkeypatch, capsys, foreground):
    existing = {"Foreground": {"foreign": public_config()}} if foreground else public_config()
    session["state"].write_text(json.dumps(existing))
    output = run_session(session, monkeypatch, capsys)
    assert json.loads(session["state"].read_text()) == existing
    assert all(call["name"] == "tailscale" and call["args"][0] != "funnel" for call in session["calls"]())
    assert "puerto público 443" in output.err


@pytest.mark.parametrize("mode", ["activation", "api-exit", "api-dies", "public-unready", "mismatch"])
def test_failure_never_reports_public_success_and_stops_owned_processes(session, monkeypatch, capsys, mode):
    original = json.loads(session["state"].read_text())
    output = run_session(session, monkeypatch, capsys, mode)
    assert "API de agentes publicada:" not in output.out
    assert "No se publica" in output.err
    assert "API de agentes y Funnel detenidos" in output.out
    assert json.loads(session["state"].read_text()) == original
    for call in session["calls"]():
        if call["name"] == "uv":
            with pytest.raises(ProcessLookupError):
                os.kill(call["pid"], 0)


@pytest.mark.parametrize("attempt", range(5))
def test_api_exit_never_answers_openapi_or_launches_funnel(session, monkeypatch, capsys, attempt):
    output = run_session(session, monkeypatch, capsys, "api-exit")
    assert "no está preparada" in output.err
    assert "API de agentes publicada:" not in output.out
    assert not session["ready"].exists()
    assert not any(url.startswith("https:") for url in session["requests"])
    assert not any(call["args"][0] == "funnel" for call in session["calls"]())


def test_occupied_api_port_does_not_launch_or_stop_its_owner(session, monkeypatch, capsys):
    class OccupiedSocket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def connect_ex(self, address):
            assert address == ("127.0.0.1", 8002)
            return 0

    monkeypatch.setattr(funnel.socket, "socket", OccupiedSocket)
    output = run_session(session, monkeypatch, capsys)
    assert all(call["name"] == "tailscale" and call["args"][0] != "funnel" for call in session["calls"]())
    assert "8002 ya está ocupado" in output.err


def test_unready_api_never_reaches_funnel(session, monkeypatch, capsys):
    monkeypatch.setenv("SHIM_MODE", "api-unready")
    original_wait = funnel.wait_api

    def fail_readiness(api, check_running):
        api.terminate()
        api.wait(timeout=5)
        return original_wait(api, check_running)

    monkeypatch.setattr(funnel, "wait_api", fail_readiness)
    output = run_session(session, monkeypatch, capsys, "api-unready")
    assert "no está preparada" in output.err
    assert not any(call["args"][0] == "funnel" for call in session["calls"]())


@pytest.fixture
def supervisor_runner():
    return f'''
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from urllib.error import URLError
spec = importlib.util.spec_from_file_location("agent_funnel", {str(ROOT / "scripts/agent_funnel.py")!r})
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
def open_schema(url, timeout):
    if not Path(os.environ["SHIM_API_READY"]).exists():
        raise URLError("the simulated API has not opened its listener")
    if os.environ["SHIM_MODE"] == "hold-verifying" and url.startswith("https:"):
        raise URLError("DNS propagation pending")
    return io.BytesIO(json.dumps({SCHEMA!r}).encode())
module.HTTP.open = open_schema
if os.environ.get("SHIM_SUPERVISOR_PID"):
    Path(os.environ["SHIM_SUPERVISOR_PID"]).write_text(str(os.getpid()))
module.main(int(sys.argv[2]) if len(sys.argv) > 1 else None,
            session_timeout=float(os.environ.get("SHIM_SESSION_TIMEOUT", module.SESSION_MAX_SECONDS)))
'''


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("stage", ["published", "verifying"])
def test_supervisor_signal_releases_foreground_and_api(session, monkeypatch, supervisor_runner, stop_signal, stage):
    monkeypatch.setenv("SHIM_MODE", "hold" if stage == "published" else "hold-verifying")
    original = json.loads(session["state"].read_text())
    process = subprocess.Popen([sys.executable, "-c", supervisor_runner], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    output = b""
    try:
        deadline = time.monotonic() + 10
        expected = b"API de agentes publicada:" if stage == "published" else b"Verificando HTTPS"
        while expected not in output and time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.1)[0]:
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    break
                output += chunk
        assert expected in output
        while "owned" not in json.loads(session["state"].read_text()).get("Foreground", {}) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "owned" in json.loads(session["state"].read_text())["Foreground"]
        process.send_signal(stop_signal)
        process.communicate(timeout=10)
        assert process.returncode == 0
        if stage == "verifying":
            assert b"API de agentes publicada:" not in output
        assert json.loads(session["state"].read_text()) == original
        assert not session["ready"].exists()
        for call in session["calls"]():
            if call["name"] == "uv" or call["args"][:2] == ["funnel", "--https=443"]:
                with pytest.raises(ProcessLookupError):
                    os.kill(call["pid"], 0)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=3)


@pytest.mark.parametrize("stop_signal", [
    signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGKILL,
    "keyboard", "supervisor", "launcher-and-supervisor", "timeout",
])
@pytest.mark.parametrize("stage", ["published", "verifying"])
def test_launcher_shutdown_releases_real_supervisor_and_detached_children(
    launcher_env, session, supervisor_runner, stop_signal, stage,
):
    project = launcher_env["project"]
    (project / "scripts").mkdir()
    (project / "scripts" / "agent_funnel.py").write_text(supervisor_runner)
    python = Path(launcher_env["env"]["UV_PROJECT_ENVIRONMENT"]) / "bin" / "python"
    python.unlink()
    python.symlink_to(sys.executable)
    tools = launcher_env["tmp"] / "tools"
    uv = tools / "uv"
    uv.write_text(uv.read_text().replace(
        'name = os.path.basename(sys.argv[0])',
        f'''if "app.agent_api_server:app" in sys.argv:
    os.execv({str(session["tools"] / "uv")!r}, [{str(session["tools"] / "uv")!r}, *sys.argv[1:]])
name = os.path.basename(sys.argv[0])''',
    ))
    (tools / "tailscale").symlink_to(session["tools"] / "tailscale")
    env = os.environ.copy()
    env.update(launcher_env["env"])
    env.update(FAKE_SERVER_MODE="block", SHIM_MODE="hold" if stage == "published" else "hold-verifying")
    supervisor_pid = launcher_env["tmp"] / "supervisor.pid"
    env["SHIM_SUPERVISOR_PID"] = str(supervisor_pid)
    if stop_signal == "timeout":
        env["SHIM_SESSION_TIMEOUT"] = "3"
    original = json.loads(session["state"].read_text())
    master, slave = pty.openpty()
    terminal = termios.tcgetattr(slave)
    terminal[3] &= ~(termios.ECHO | termios.ECHONL)
    termios.tcsetattr(slave, termios.TCSANOW, terminal)
    process = subprocess.Popen(
        ["/bin/bash", str(project / "run.sh")], cwd=launcher_env["caller"], env=env,
        stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
    )
    os.close(slave)
    output = b""
    try:
        deadline = time.monotonic() + 10
        while b"[s/N]" not in output and time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.1)[0]:
                output += os.read(process.stdout.fileno(), 4096)
        assert b"[s/N]" in output
        assert session["calls"]() == []
        os.write(master, b"s\n")
        expected = b"API de agentes publicada:" if stage == "published" else b"Verificando HTTPS"
        while expected not in output and time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.1)[0]:
                chunk = os.read(process.stdout.fileno(), 4096)
                assert chunk, output.decode()
                output += chunk
        assert expected in output
        while "owned" not in json.loads(session["state"].read_text()).get("Foreground", {}) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "owned" in json.loads(session["state"].read_text())["Foreground"]
        published_pids = [
            call["pid"] for call in session["calls"]()
            if call["name"] == "uv" or call["args"][:2] == ["funnel", "--https=443"]
        ]
        assert len(published_pids) == 2
        if stop_signal in ("supervisor", "launcher-and-supervisor"):
            if stop_signal == "launcher-and-supervisor":
                os.killpg(process.pid, signal.SIGKILL)
            os.kill(int(supervisor_pid.read_text()), signal.SIGKILL)
        elif stop_signal == "timeout":
            pass
        elif stop_signal == "keyboard":
            os.write(master, b"\x03")
        else:
            os.killpg(process.pid, stop_signal)
        if stop_signal not in ("supervisor", "timeout"):
            code = process.wait(timeout=10)
            if stop_signal in (signal.SIGKILL, "launcher-and-supervisor"):
                expected_code = -signal.SIGKILL
            else:
                expected_code = 128 + (signal.SIGINT if stop_signal == "keyboard" else stop_signal)
            assert code == expected_code
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if (json.loads(session["state"].read_text()) == original
                    and not session["ready"].exists()
                    and not any(process_is_running(pid) for pid in published_pids)):
                break
            time.sleep(0.05)
        assert json.loads(session["state"].read_text()) == original
        assert not session["ready"].exists()
        if stop_signal in ("supervisor", "timeout"):
            assert process.poll() is None
            time.sleep(0.5)
            assert json.loads(session["state"].read_text()) == original
            assert not session["ready"].exists()
        assert not any(process_is_running(pid) for pid in published_pids)
        assert not any("scripts/agent_funnel.py" in call["args"] for call in command_log(launcher_env))
    finally:
        os.close(master)
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=10)
        for pid_file in (launcher_env["pid"], launcher_env["worker_pid"]):
            if pid_file.exists() and process_is_running(int(pid_file.read_text())):
                os.killpg(int(launcher_env["pid"].read_text()), signal.SIGTERM)
        process.stdout.close()
        process.stderr.close()


def test_supervisor_requires_launcher_identity_before_starting_any_process(session):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/agent_funnel.py")],
        capture_output=True, text=True, timeout=5,
    )
    assert result.returncode == 2
    assert "--launcher-pid" in result.stderr
    assert session["calls"]() == []


def test_lost_launcher_prevents_api_start(session):
    with pytest.raises(SystemExit) as error:
        funnel.main(launcher_pid=-1)
    assert error.value.code == 0
    assert session["calls"]() == []


@pytest.mark.parametrize("child", ["api", "funnel"])
def test_repeated_stop_signals_during_spawn_do_not_lose_the_child(session, monkeypatch, child):
    handlers = {}
    monkeypatch.setattr(funnel.signal, "signal", lambda sig, handler: handlers.update({sig: handler}))
    original_popen = subprocess.Popen
    children = []

    def spawn(args, **kwargs):
        process = original_popen(args, **kwargs)
        if kwargs.get("start_new_session"):
            children.append(process)
            if (child == "api" and args[0] == "uv") or (child == "funnel" and args[1] == "funnel"):
                handlers[signal.SIGTERM](signal.SIGTERM, None)
                handlers[signal.SIGINT](signal.SIGINT, None)
        return process

    monkeypatch.setattr(funnel.subprocess, "Popen", spawn)
    with pytest.raises(SystemExit) as error:
        funnel.main()
    assert error.value.code == 0
    assert len(children) == (1 if child == "api" else 2)
    assert all(process.poll() is not None for process in children)
    assert not session["ready"].exists()
    assert not json.loads(session["state"].read_text()).get("Foreground")


class ControlledClock:
    def __init__(self):
        self.now = 0
        self.sleeps = []
        self.after_sleep = lambda: None

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.sleeps.append(seconds)
        self.after_sleep()


class ProcessState:
    returncode = None

    def poll(self):
        return self.returncode


@pytest.fixture
def public_wait(monkeypatch):
    clock = ControlledClock()
    api = ProcessState()
    process = ProcessState()
    status = node_status()
    calls = []

    def cli_json(cli, *args):
        calls.append(args)
        if args == ("status",):
            return status
        assert args == ("funnel", "status")
        return {"Foreground": {"owned": public_config()}}

    monkeypatch.setattr(funnel, "time", clock)
    monkeypatch.setattr(funnel, "cli_json", cli_json)
    monkeypatch.setattr(funnel, "schema", lambda url: SCHEMA)
    return {"clock": clock, "api": api, "process": process, "status": status, "calls": calls}


def verify_public(public_wait):
    return funnel.wait_public("synthetic-cli", public_wait["api"], public_wait["process"], {}, HOSTNAME, SCHEMA, lambda: None)


def test_https_can_succeed_near_end_of_ten_minute_dns_window(public_wait, monkeypatch, capsys):
    clock = public_wait["clock"]

    def schema(url):
        assert url == "https://" + HOSTNAME
        if clock.now < 598:
            raise URLError("DNS propagation pending")
        return SCHEMA

    monkeypatch.setattr(funnel, "schema", schema)
    assert verify_public(public_wait) == "https://" + HOSTNAME
    assert clock.now == 598
    assert "Verificando HTTPS (hasta 10 minutos" in capsys.readouterr().out


def test_https_verification_fails_at_ten_minutes_without_real_wait(public_wait, monkeypatch):
    def schema(url):
        raise URLError("DNS propagation pending")

    monkeypatch.setattr(funnel, "schema", schema)
    with pytest.raises(ValueError, match="en 10 minutos"):
        verify_public(public_wait)
    assert public_wait["clock"].now == 600
    assert sum(public_wait["clock"].sleeps) == 600


def test_http_response_after_deadline_is_not_reported_as_success(public_wait, monkeypatch):
    def schema(url):
        public_wait["clock"].now = 601
        return SCHEMA

    monkeypatch.setattr(funnel, "schema", schema)
    with pytest.raises(ValueError, match="en 10 minutos"):
        verify_public(public_wait)
    assert public_wait["clock"].sleeps == []


def test_timeout_notifies_failure_and_cleans_up_while_local_app_remains(session, monkeypatch, capsys):
    original_wait = funnel.wait_public
    original_state = json.loads(session["state"].read_text())
    clock = ControlledClock()

    def wait_public(*args):
        monkeypatch.setattr(funnel, "time", clock)
        monkeypatch.setattr(funnel, "cli_json", lambda cli, *command: (
            node_status() if command == ("status",) else {"Foreground": {"owned": public_config()}}
        ))
        return original_wait(*args)

    monkeypatch.setattr(funnel, "wait_public", wait_public)
    output = run_session(session, monkeypatch, capsys, "hold-verifying")
    assert clock.now == 600
    assert "Verificando HTTPS" in output.out
    assert "No se publica la API" in output.err
    assert "en 10 minutos" in output.err
    assert "API de agentes publicada:" not in output.out
    assert "API de agentes y Funnel detenidos" in output.out
    assert not session["ready"].exists()
    assert json.loads(session["state"].read_text()) == original_state


@pytest.mark.parametrize("missing", ["port", "magicdns", "certificate", "connection"])
def test_lost_prerequisite_ends_https_wait_immediately(public_wait, monkeypatch, missing):
    def revoke():
        status = public_wait["status"]
        if missing == "port":
            status["Self"]["CapMap"].pop(PORT_CAPABILITY)
        elif missing == "magicdns":
            status["CurrentTailnet"]["MagicDNSEnabled"] = False
        elif missing == "certificate":
            status["CertDomains"] = []
        else:
            status["BackendState"] = "NeedsLogin"

    def schema(url):
        raise URLError("DNS propagation pending")

    monkeypatch.setattr(funnel, "schema", schema)
    public_wait["clock"].after_sleep = revoke
    with pytest.raises(ValueError):
        verify_public(public_wait)
    assert public_wait["clock"].now == 2
    assert public_wait["calls"][-1] == ("status",)


@pytest.mark.parametrize("name", ["api", "process"])
def test_dead_process_ends_https_wait_before_cli_or_http(public_wait, name):
    public_wait[name].returncode = 1
    with pytest.raises(ValueError, match="se ha detenido"):
        verify_public(public_wait)
    assert public_wait["calls"] == []
    assert public_wait["clock"].now == 0


def test_process_death_during_node_status_does_not_query_config_or_http(public_wait, monkeypatch):
    def cli_json(cli, *args):
        assert args == ("status",)
        public_wait["api"].returncode = 1
        return public_wait["status"]

    monkeypatch.setattr(funnel, "cli_json", cli_json)
    with pytest.raises(ValueError, match="se ha detenido"):
        verify_public(public_wait)
    assert public_wait["clock"].now == 0


@pytest.mark.parametrize("name", ["api", "process"])
def test_process_death_during_http_never_reports_success_or_waits(public_wait, monkeypatch, name):
    def schema(url):
        public_wait[name].returncode = 1
        return SCHEMA

    monkeypatch.setattr(funnel, "schema", schema)
    with pytest.raises(ValueError, match="se ha detenido"):
        verify_public(public_wait)
    assert public_wait["clock"].now == 0
