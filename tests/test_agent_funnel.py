import importlib.util
import io
import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("agent_funnel", ROOT / "scripts/agent_funnel.py")
funnel = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(funnel)
HOSTNAME = "synthetic.example.ts.net"
SCHEMA = {"openapi": "3.1.0", "paths": {"/api/v1/accounts": {}}}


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
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    time.sleep(60)
elif args == ["version"]:
    print(os.environ.get("SHIM_VERSION", "1.96.5"))
elif args == ["status", "--json"]:
    print(json.dumps({"BackendState": "NeedsLogin" if mode == "login" else "Running", "Self": {
        "Online": True, "DNSName": "synthetic.example.ts.net.",
        "CapMap": {"https": [], "funnel": []} if mode != "disabled" else {}}}))
elif args in (["serve", "status", "--json"], ["funnel", "status", "--json"]):
    print(state.read_text())
elif args == ["funnel", "--https=443", "http://127.0.0.1:8002"]:
    if mode == "activation":
        print("Funnel requires activation")
        sys.exit(0)
    previous = json.loads(state.read_text())
    config = json.loads(state.read_text())
    config.setdefault("Foreground", {})["owned"] = json.loads(os.environ["SHIM_CONFIG"])
    state.write_text(json.dumps(config))
    def cleanup(*_):
        state.write_text(json.dumps(previous))
        sys.exit(0)
    signal.signal(signal.SIGTERM, cleanup)
    if mode == "api-dies":
        calls = [json.loads(line) for line in Path(os.environ["SHIM_LOG"]).read_text().splitlines()]
        os.kill(next(call["pid"] for call in calls if call["name"] == "uv"), signal.SIGTERM)
    time.sleep(0.7 if mode != "hold" else 60)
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
    monkeypatch.setenv("SHIM_CONFIG", json.dumps(public_config()))
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "synthetic.sqlite3"))
    monkeypatch.setattr(funnel.signal, "signal", lambda *_: None)
    requests = []

    def open_schema(url, timeout):
        requests.append(url)
        with log.open("a") as events:
            events.write(json.dumps({"name": "http", "args": [url], "db": os.environ["BORJA_ACCOUNTS_DB"]}) + "\n")
        if os.environ.get("SHIM_MODE") == "api-unready" and url.startswith("http:"):
            raise URLError("not ready")
        if os.environ.get("SHIM_MODE") == "public-unready" and url.startswith("https:"):
            raise URLError("not reachable")
        result = {"openapi": "3.1.0", "paths": {}} if os.environ.get("SHIM_MODE") == "mismatch" and url.startswith("https:") else SCHEMA
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(funnel.HTTP, "open", open_schema)

    def calls():
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    yield {"tools": tools, "state": state, "calls": calls, "requests": requests}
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


def test_missing_cli_leaves_local_product_running(session, monkeypatch, capsys):
    (session["tools"] / "tailscale").unlink()
    output = run_session(session, monkeypatch, capsys)
    assert session["calls"]() == []
    assert "Falta la CLI" in output.err
    assert "local sigue disponible" in output.out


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
    assert "local sigue disponible" in output.out
    assert json.loads(session["state"].read_text()) == original
    for call in session["calls"]():
        if call["name"] == "uv":
            with pytest.raises(ProcessLookupError):
                os.kill(call["pid"], 0)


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

    def fail_readiness(api):
        api.terminate()
        api.wait(timeout=5)
        return original_wait(api)

    monkeypatch.setattr(funnel, "wait_api", fail_readiness)
    output = run_session(session, monkeypatch, capsys, "api-unready")
    assert "no está preparada" in output.err
    assert not any(call["args"][0] == "funnel" for call in session["calls"]())


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_supervisor_signal_releases_foreground_and_api(session, monkeypatch, stop_signal):
    monkeypatch.setenv("SHIM_MODE", "hold")
    original = json.loads(session["state"].read_text())
    runner = (
        "import importlib.util,io,json; "
        f"spec=importlib.util.spec_from_file_location('agent_funnel',{str(ROOT / 'scripts/agent_funnel.py')!r}); "
        "module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); "
        f"module.HTTP.open=lambda *args,**kwargs:io.BytesIO(json.dumps({SCHEMA!r}).encode()); "
        "module.main()"
    )
    process = subprocess.Popen([sys.executable, "-c", runner], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    output = b""
    try:
        deadline = time.monotonic() + 10
        while b"API de agentes publicada:" not in output and time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.1)[0]:
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    break
                output += chunk
        assert b"API de agentes publicada:" in output
        process.send_signal(stop_signal)
        process.communicate(timeout=10)
        assert process.returncode == 0
        assert json.loads(session["state"].read_text()) == original
        for call in session["calls"]():
            if call["name"] == "uv" or call["args"][:2] == ["funnel", "--https=443"]:
                with pytest.raises(ProcessLookupError):
                    os.kill(call["pid"], 0)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=3)
