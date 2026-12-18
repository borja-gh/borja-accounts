"""Supervise the optional API listener and an ephemeral Tailscale Funnel session."""

import argparse
import json
import os
import pwd
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener


API_URL = "http://127.0.0.1:8002"
DISCOVERY_PATH = "/api/v1/openapi.json"
PUBLIC_VERIFY_TIMEOUT = 600
SESSION_MAX_SECONDS = 30 * 60
HTTP = build_opener(ProxyHandler({}))
PREREQUISITES = (
    "Revisa Tailscale conectado, MagicDNS, HTTPS y el permiso Funnel para este nodo en "
    "https://tailscale.com/kb/1223/tailscale-funnel. "
    "En macOS usa la variante open source con tailscale/tailscaled y su CLI en PATH. "
    "Completa los requisitos manualmente y vuelve a ejecutar ./run.sh."
)


def cli_json(cli, *args):
    result = subprocess.run(
        [cli, *args, "--json"], stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=5, check=True,
    )
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise ValueError("La CLI Tailscale no devuelve un estado JSON compatible.")
    return value


def check_cli(cli):
    result = subprocess.run(
        [cli, "version"], stdin=subprocess.DEVNULL, capture_output=True,
        text=True, timeout=5, check=True,
    )
    version = re.match(r"(\d+)\.(\d+)\.", result.stdout)
    if version is None or tuple(map(int, version.groups())) < (1, 52):
        raise ValueError("Se requiere Tailscale 1.52 o posterior para Funnel en primer plano.")
    if sys.platform == "darwin" and "/Contents/MacOS/" in str(Path(cli).resolve()):
        raise ValueError("Usa la CLI de la variante open source de Tailscale para macOS.")


def prepare_homebrew():
    brew = shutil.which("brew")
    cli = shutil.which("tailscale")
    if not brew or not cli:
        return
    prefix = subprocess.run(
        [brew, "--prefix", "--installed", "tailscale"], stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=5,
    )
    if prefix.returncode or (Path(prefix.stdout.strip()) / "bin" / "tailscale").resolve() != Path(cli).resolve():
        return

    check_cli(cli)
    try:
        status = cli_json(cli, "status")
    except subprocess.CalledProcessError as error:
        if "failed to connect to local Tailscale service" not in error.stderr:
            raise
        print("El servicio Tailscale está parado. Arrancando con sudo brew services start tailscale.", flush=True)
        subprocess.run(["sudo", brew, "services", "start", "tailscale"], check=True)
        deadline = time.monotonic() + 10
        while True:
            try:
                status = cli_json(cli, "status")
            except subprocess.CalledProcessError as error:
                if "failed to connect to local Tailscale service" not in error.stderr or time.monotonic() >= deadline:
                    raise
            else:
                if status.get("BackendState") not in {"NoState", "Starting"} or time.monotonic() >= deadline:
                    break
            time.sleep(0.25)

    if status.get("BackendState") in {"Stopped", "NeedsLogin"}:
        print("Conectando el nodo con sudo tailscale up. Si aparece un enlace, completa el inicio de sesión.", flush=True)
        subprocess.run(["sudo", cli, "up", "--timeout=2m"], check=True)
        status = cli_json(cli, "status")

    check_node(status)
    prefs = subprocess.run(
        [cli, "debug", "prefs"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=True,
    )
    username = pwd.getpwuid(os.getuid()).pw_name
    if json.loads(prefs.stdout).get("OperatorUser") != username:
        print(f"Configurando {username} como operador de Tailscale con sudo.", flush=True)
        subprocess.run(["sudo", cli, "set", f"--operator={username}"], check=True)


def configs(config):
    yield config
    yield from (config.get("Foreground") or {}).values()


def has_listener(config):
    return any(
        "443" in (item.get("TCP") or {})
        or any(key.endswith(":443") for key in (item.get("Web") or {}))
        or any(key.endswith(":443") for key in (item.get("AllowFunnel") or {}))
        for item in configs(config)
    )


def check_node(status):
    node = status.get("Self") or {}
    if status.get("BackendState") != "Running" or node.get("Online") is not True:
        raise ValueError("Tailscale no está conectado; inicia sesión y conecta el nodo manualmente.")
    capabilities = set(node.get("Capabilities") or []) | set(node.get("CapMap") or {})
    if not {"https", "funnel"}.issubset(capabilities):
        raise ValueError("HTTPS o Funnel requieren activación previa en la tailnet.")
    if not allows_funnel_443(capabilities):
        raise ValueError("El permiso Funnel de este nodo no autoriza el puerto público 443.")
    if (status.get("CurrentTailnet") or {}).get("MagicDNSEnabled") is False:
        raise ValueError("MagicDNS está desactivado en la tailnet.")
    hostname = (node.get("DNSName") or "").rstrip(".")
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net", hostname, re.IGNORECASE):
        raise ValueError("Tailscale no proporciona un nombre DNS válido *.ts.net.")
    domains = status.get("CertDomains")
    if domains is not None:
        domains = {domain.rstrip(".").lower() for domain in domains}
        certificate_name = hostname.lower()
        if certificate_name not in domains and "*." + certificate_name.partition(".")[2] not in domains:
            raise ValueError("Tailscale no permite emitir un certificado HTTPS para el nombre de este nodo.")
    return hostname


def allows_funnel_443(capabilities):
    base = "https://tailscale.com/cap/funnel-ports"
    for capability in capabilities:
        if not capability.startswith(base + "?"):
            continue
        parsed = urlsplit(capability)
        if parsed._replace(query="").geturl() != base:
            continue
        ports = parse_qs(parsed.query).get("ports", [""])[0]
        for item in ports.split(","):
            match = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", item)
            if match:
                first = int(match[1])
                last = int(match[2] or match[1])
                if 0 <= first <= 443 <= last <= 65535:
                    return True
    return False


def schema(url):
    with HTTP.open(url + DISCOVERY_PATH, timeout=2) as response:
        result = json.load(response)
    if not isinstance(result, dict) or "openapi" not in result or "paths" not in result:
        raise ValueError("La ruta de descubrimiento no devuelve OpenAPI.")
    return result


def wait_api(api, check_running):
    deadline = time.monotonic() + 10
    while api.poll() is None and time.monotonic() < deadline:
        check_running()
        try:
            result = schema(API_URL)
            check_running()
            if api.poll() is None:
                return result
        except (OSError, URLError, ValueError):
            pass
        time.sleep(0.2)
    check_running()
    raise ValueError("La API de agentes no está preparada en 127.0.0.1:8002.")


def session_active(config, previous, hostname):
    host_port = hostname + ":443"
    for session, item in (config.get("Foreground") or {}).items():
        if session in (previous.get("Foreground") or {}):
            continue
        handlers = ((item.get("Web") or {}).get(host_port) or {}).get("Handlers") or {}
        if (
            (item.get("TCP") or {}).get("443", {}).get("HTTPS") is True
            and (item.get("AllowFunnel") or {}).get(host_port) is True
            and handlers == {"/": {"Proxy": API_URL}}
        ):
            return True
    return False


def wait_public(cli, api, funnel, previous, hostname, expected, check_running):
    def check_processes():
        check_running()
        if api.poll() is not None or funnel.poll() is not None:
            raise ValueError("La API o Funnel se ha detenido durante la verificación HTTPS.")

    print("Verificando HTTPS (hasta 10 minutos por propagación DNS). El producto local sigue disponible.", flush=True)
    deadline = time.monotonic() + PUBLIC_VERIFY_TIMEOUT
    url = "https://" + hostname
    while time.monotonic() < deadline:
        check_processes()
        if check_node(cli_json(cli, "status")) != hostname:
            raise ValueError("El nombre del nodo Tailscale ha cambiado; vuelve a ejecutar ./run.sh.")
        check_processes()
        config = cli_json(cli, "funnel", "status")
        check_processes()
        actual = None
        if session_active(config, previous, hostname):
            try:
                actual = schema(url)
            except (OSError, URLError, ValueError):
                pass
        check_processes()
        if actual == expected and time.monotonic() <= deadline:
            return url
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(2, remaining))
    raise ValueError("Funnel no se ha verificado por HTTPS en 10 minutos; revisa DNS, certificados y permisos.")


def watch_group(group_id, lifetime):
    stopping = False

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    for stop_signal in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(stop_signal, request_stop)
    deadline = time.monotonic() + lifetime
    wall_deadline = time.time() + lifetime
    print("ready", flush=True)
    while True:
        remaining = min(deadline - time.monotonic(), wall_deadline - time.time())
        if stopping or remaining <= 0 or select.select([sys.stdin], [], [], min(0.5, remaining))[0]:
            break
    for stop_signal in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(stop_signal, signal.SIG_IGN)
    os.killpg(group_id, signal.SIGTERM)
    time.sleep(5)
    os.killpg(group_id, signal.SIGKILL)


def stop(process, shared_group=False):
    if process is not None:
        terminate = os.kill if shared_group else os.killpg
        try:
            terminate(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            terminate(process.pid, signal.SIGKILL)
            process.wait()


def main(launcher_pid=None, session_timeout=SESSION_MAX_SECONDS):
    api = funnel = guardian = None
    stopping = False
    deadline = time.monotonic() + session_timeout
    wall_deadline = time.time() + session_timeout

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    def check_running():
        owner_closed = launcher_pid is not None and (
            os.getppid() != launcher_pid or bool(select.select([sys.stdin], [], [], 0)[0])
        )
        if time.monotonic() >= deadline or time.time() >= wall_deadline:
            print("Apertura caducada. Vuelve a ejecutar ./run.sh y confirma para publicar de nuevo.", flush=True)
            raise SystemExit(0)
        if stopping or owner_closed or (guardian is not None and guardian.poll() is not None):
            raise SystemExit(0)

    # Defer shutdown until Popen has assigned its child, including repeated signals.
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGHUP, request_stop)
    with tempfile.TemporaryDirectory(prefix="accounts-funnel-") as temporary:
        log_path = Path(temporary) / "session.log"
        try:
            check_running()
            if launcher_pid is not None:
                if os.getpgrp() != os.getpid():
                    raise ValueError("El supervisor debe arrancar en su propio grupo mediante ./run.sh.")
                # The guard shares the children's group and survives a killed supervisor.
                guardian = subprocess.Popen(
                    [sys.executable, str(Path(__file__).resolve()), "--watch-group", str(os.getpgrp()),
                     "--lifetime", str(session_timeout)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                )
                if not select.select([guardian.stdout], [], [], 5)[0] or guardian.stdout.readline() != b"ready\n":
                    raise ValueError("La protección de cierre no está preparada; no se abre la API.")
                guardian.stdout.close()
                check_running()
            cli = shutil.which("tailscale")
            if cli is None:
                raise ValueError("Falta la CLI tailscale en PATH; el uso local no la necesita.")
            check_cli(cli)
            hostname = check_node(cli_json(cli, "status"))
            previous = cli_json(cli, "serve", "status")
            if has_listener(previous):
                raise ValueError(
                    "Serve/Funnel ya usa el puerto público 443; se conserva su configuración. "
                    "Revisa tailscale serve status y libera ese listener con su propietario antes de reintentar."
                )
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", 8002)) == 0:
                    raise ValueError("El puerto 8002 ya está ocupado; cierra su propietario antes de reintentar.")
            with log_path.open("w") as log:
                check_running()
                api = subprocess.Popen(
                    ["uv", "run", "--frozen", "uvicorn", "app.agent_api_server:app",
                     "--host", "127.0.0.1", "--port", "8002"],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=launcher_pid is None,
                )
                expected = wait_api(api, check_running)
                check_running()
                if check_node(cli_json(cli, "status")) != hostname:
                    raise ValueError("El nombre del nodo Tailscale ha cambiado durante el arranque.")
                previous = cli_json(cli, "serve", "status")
                if has_listener(previous):
                    raise ValueError("Serve/Funnel ha ocupado el puerto 443 durante el arranque; se conserva.")
                if api.poll() is not None:
                    raise ValueError("La API se ha detenido antes de iniciar Funnel.")
                check_running()
                funnel = subprocess.Popen(
                    [cli, "funnel", "--https=443", API_URL],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=launcher_pid is None,
                )
                url = wait_public(cli, api, funnel, previous, hostname, expected, check_running)
                print(f"API de agentes publicada: {url}\nDescubrimiento OpenAPI: {url}{DISCOVERY_PATH}", flush=True)
                while api.poll() is None and funnel.poll() is None:
                    check_running()
                    time.sleep(0.5)
                check_running()
                raise ValueError("El proceso API o Funnel se ha detenido; se retira la publicación de esta ejecución.")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"No se publica la API: {error}\n{PREREQUISITES}", file=sys.stderr, flush=True)
            if log_path.exists():
                print(log_path.read_text(), file=sys.stderr, flush=True)
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            stop(funnel, shared_group=guardian is not None)
            stop(api, shared_group=guardian is not None)
            if guardian is not None:
                guardian.stdin.close()
            print("API de agentes y Funnel detenidos.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--launcher-pid", type=int)
    mode.add_argument("--watch-group", type=int, help=argparse.SUPPRESS)
    mode.add_argument("--prepare-homebrew", action="store_true")
    parser.add_argument("--lifetime", type=float, default=SESSION_MAX_SECONDS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.watch_group is not None:
        watch_group(args.watch_group, args.lifetime)
    elif args.prepare_homebrew:
        try:
            prepare_homebrew()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            sys.exit(f"No se publica la API: {detail.strip()}\nEl panel local sigue disponible.")
    else:
        main(args.launcher_pid)
