"""Supervise the optional API listener and an ephemeral Tailscale Funnel session."""

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


API_URL = "http://127.0.0.1:8002"
DISCOVERY_PATH = "/api/v1/openapi.json"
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
    hostname = (node.get("DNSName") or "").rstrip(".")
    if not re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+\.ts\.net", hostname):
        raise ValueError("Tailscale no proporciona un nombre DNS válido *.ts.net.")
    return hostname


def schema(url):
    with HTTP.open(url + DISCOVERY_PATH, timeout=2) as response:
        result = json.load(response)
    if not isinstance(result, dict) or "openapi" not in result or "paths" not in result:
        raise ValueError("La ruta de descubrimiento no devuelve OpenAPI.")
    return result


def wait_api(api):
    deadline = time.monotonic() + 10
    while api.poll() is None and time.monotonic() < deadline:
        try:
            result = schema(API_URL)
            if api.poll() is None:
                return result
        except (OSError, URLError, ValueError):
            pass
        time.sleep(0.2)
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


def wait_public(cli, api, funnel, previous, hostname, expected):
    deadline = time.monotonic() + 30
    url = "https://" + hostname
    while api.poll() is None and funnel.poll() is None and time.monotonic() < deadline:
        config = cli_json(cli, "funnel", "status")
        if session_active(config, previous, hostname):
            try:
                if schema(url) == expected and api.poll() is None and funnel.poll() is None:
                    return url
            except (OSError, URLError, ValueError):
                pass
        time.sleep(0.2)
    raise ValueError("Funnel no se ha verificado por HTTPS; puede requerir activación, permisos o propagación DNS.")


def stop(process):
    if process is not None:
        # uv may retain a uvicorn child; terminate only this invocation's process group.
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def main():
    api = funnel = None
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix="accounts-funnel-") as temporary:
        log_path = Path(temporary) / "session.log"
        try:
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
                api = subprocess.Popen(
                    ["uv", "run", "--frozen", "uvicorn", "app.agent_api_server:app",
                     "--host", "127.0.0.1", "--port", "8002"],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                )
                expected = wait_api(api)
                previous = cli_json(cli, "serve", "status")
                if has_listener(previous):
                    raise ValueError("Serve/Funnel ha ocupado el puerto 443 durante el arranque; se conserva.")
                funnel = subprocess.Popen(
                    [cli, "funnel", "--https=443", API_URL],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                )
                url = wait_public(cli, api, funnel, previous, hostname, expected)
                print(f"API de agentes publicada: {url}\nDescubrimiento OpenAPI: {url}{DISCOVERY_PATH}", flush=True)
                while api.poll() is None and funnel.poll() is None:
                    time.sleep(0.5)
                raise ValueError("El proceso API o Funnel se ha detenido; se retira la publicación de esta ejecución.")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"No se publica la API: {error}\n{PREREQUISITES}", file=sys.stderr, flush=True)
            if log_path.exists():
                print(log_path.read_text(), file=sys.stderr, flush=True)
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            stop(funnel)
            stop(api)
            print("La aplicación local sigue disponible mientras ./run.sh esté en ejecución.", flush=True)


if __name__ == "__main__":
    main()
