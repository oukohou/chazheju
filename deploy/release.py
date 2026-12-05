#!/usr/bin/env python3
"""Render and atomically install the /chazheju production location.

Run this on the deployment host as root from a staged application directory.
It never reads or writes OAuth credentials.  The optional systemd drop-in only
references /etc/chazheju/oauth.env and therefore remains safe when that file
does not exist.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen


APP_DIR = Path("/opt/chazheju")
LOCATION = APP_DIR / "location.conf"
DROPIN = Path("/etc/systemd/system/chazheju-search.service.d/oauth.conf")
BACKUP_ROOT = Path("/var/backups/chazheju")
TEMPLATE = Path(__file__).with_name("location.conf.in")
REQUIRED = (
    "server.py",
    "evidence.py",
    "attribution.py",
    "rankings.py",
    "zhihu_auth.py",
    "index.html",
    "check-desk.webp",
    "extension.zip",
    "configure_oauth.py",
)
INLINE_SCRIPT = re.compile(r"<script(?:\s[^>]*)?>(.*?)</script\s*>", re.DOTALL | re.IGNORECASE)


def fail(message: str) -> "NoReturn":
    raise RuntimeError(message)


def run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=check, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def verify_source(source: Path) -> Path:
    source = source.resolve()
    if not source.is_dir():
        fail(f"source directory does not exist: {source}")
    missing = [name for name in REQUIRED if not source_file(source, name).is_file()]
    if missing:
        fail("missing staged files: " + ", ".join(missing))
    if not TEMPLATE.is_file():
        fail(f"missing location template: {TEMPLATE}")
    return source


def source_file(source: Path, name: str) -> Path:
    direct = source / name
    if direct.is_file():
        return direct
    if name == "configure_oauth.py":
        return source / "deploy" / name
    return direct


def script_hash(index: Path) -> str:
    # HTML parsing normalizes CRLF and CR to LF before the browser checks CSP.
    matches = INLINE_SCRIPT.findall(index.read_text(encoding="utf-8"))
    if len(matches) != 1:
        fail(f"expected exactly one inline script in {index}, found {len(matches)}")
    digest = base64.b64encode(hashlib.sha256(matches[0].encode("utf-8")).digest()).decode("ascii")
    return digest


def proxy_locations() -> str:
    # Only the first-party page can attach its account to a check. Evaluate
    # these variables in the server rewrite phase, before location selection.
    return r'''
set $chazheju_check_cookie "";
set $chazheju_check_source "$http_origin|$http_sec_fetch_site";
if ($http_origin = "https://43.138.157.241") {
    set $chazheju_check_cookie "chazheju_session=$cookie_chazheju_session";
}
if ($chazheju_check_source = "|same-origin") {
    set $chazheju_check_cookie "chazheju_session=$cookie_chazheju_session";
}

location = /chazheju/api/check {
    if ($request_method = OPTIONS) {
        add_header Access-Control-Allow-Origin "null" always;
        add_header Access-Control-Allow-Methods "POST, OPTIONS" always;
        add_header Access-Control-Allow-Headers "Content-Type" always;
        add_header Access-Control-Max-Age "600" always;
        return 204;
    }
    add_header Access-Control-Allow-Origin "null" always;
    add_header Access-Control-Allow-Methods "POST, OPTIONS" always;
    add_header Access-Control-Allow-Headers "Content-Type" always;
    add_header Cache-Control "no-store" always;
    add_header X-Content-Type-Options "nosniff" always;
    access_log off;
    client_max_body_size 8k;
    client_body_timeout 10s;
    proxy_connect_timeout 3s;
    proxy_read_timeout 42s;
    proxy_send_timeout 10s;
    proxy_pass_request_headers off;
    proxy_set_header Content-Type $content_type;
    proxy_set_header Content-Length $content_length;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header Host $host;
    proxy_set_header Origin $http_origin;
    proxy_set_header Sec-Fetch-Site $http_sec_fetch_site;
    proxy_set_header Cookie $chazheju_check_cookie;
    proxy_set_header Authorization "";
    proxy_pass http://127.0.0.1:18772/api/check;
}

location = /chazheju/api/me {
    proxy_pass http://127.0.0.1:18772/api/me;
    proxy_pass_request_headers on;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header Authorization "";
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    proxy_send_timeout 10s;
    proxy_redirect off;
    access_log off;
    add_header Cache-Control "no-store" always;
}

location = /chazheju/api/rankings {
    proxy_pass http://127.0.0.1:18772/api/rankings;
    proxy_pass_request_headers on;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header Authorization "";
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    proxy_send_timeout 10s;
    proxy_redirect off;
    access_log off;
    add_header Cache-Control "no-store" always;
}

location = /chazheju/auth/login {
    proxy_pass http://127.0.0.1:18772/auth/login;
    proxy_pass_request_headers on;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header Authorization "";
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    proxy_send_timeout 10s;
    proxy_redirect off;
    access_log off;
    add_header Cache-Control "no-store" always;
}

location = /chazheju/auth/callback {
    proxy_pass http://127.0.0.1:18772/auth/callback;
    proxy_pass_request_headers on;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header Authorization "";
    proxy_connect_timeout 3s;
    proxy_read_timeout 12s;
    proxy_send_timeout 10s;
    proxy_redirect off;
    access_log off;
    log_not_found off;
    add_header Cache-Control "no-store" always;
}

location = /chazheju/auth/logout {
    proxy_pass http://127.0.0.1:18772/auth/logout;
    proxy_pass_request_headers on;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header Origin $http_origin;
    proxy_set_header Authorization "";
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    proxy_send_timeout 10s;
    proxy_redirect off;
    access_log off;
    add_header Cache-Control "no-store" always;
}
'''.strip()


def render_location(source: Path) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("@SCRIPT_SHA256@", script_hash(source / "index.html")).replace(
        "@PROXY_LOCATIONS@", proxy_locations()
    )


def check_python(source: Path) -> None:
    python = shutil.which("python3") or shutil.which("python")
    if not python:
        fail("python3 is required for a preflight compile check")
    # Parse into an AST instead of writing __pycache__ into the staged source.
    command = [
        python,
        "-B",
        "-c",
        "import ast, pathlib, sys; [ast.parse(pathlib.Path(name).read_text(encoding='utf-8'), filename=name) for name in sys.argv[1:]]",
        *(str(source_file(source, name)) for name in REQUIRED if name.endswith(".py")),
    ]
    run(command)


def copy_tree(source: Path, destination: Path) -> None:
    destination.mkdir(mode=0o755, parents=True, exist_ok=True)
    for name in REQUIRED:
        input_file = source_file(source, name)
        target_file = destination / name
        shutil.copy2(input_file, target_file)
    optional = source / "demo.mp4"
    if optional.is_file():
        shutil.copy2(optional, destination / "demo.mp4")
    elif (APP_DIR / "demo.mp4").is_file():
        shutil.copy2(APP_DIR / "demo.mp4", destination / "demo.mp4")


def wait_for_health() -> None:
    deadline = time.monotonic() + 20
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:18772/health", timeout=3) as response:
                if response.status == 200:
                    return
                last_error = f"HTTP {response.status}"
        except OSError as exc:
            last_error = exc
        time.sleep(0.5)
    fail(f"local health check failed: {last_error}")


def restore_path(backup: Path, target: Path) -> None:
    if target.exists() or target.is_symlink():
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()
    if backup.exists():
        os.rename(backup, target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", nargs="?", default=".")
    args = parser.parse_args()
    if os.geteuid() != 0:
        fail("run this release script as root")
    source = verify_source(Path(args.source_root))
    check_python(source)
    rendered = render_location(source)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + f"-{time.time_ns() % 1000000:06d}"
    backup = BACKUP_ROOT / stamp
    staged = APP_DIR.with_name(APP_DIR.name + ".stage-" + stamp)
    old_app = backup / "app"
    old_location = backup / "location.conf"
    old_dropin = backup / "oauth.conf"
    app_moved = location_installed = dropin_installed = False
    try:
        BACKUP_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        staged.mkdir(mode=0o755, parents=True)
        copy_tree(source, staged)
        missing_staged = [name for name in REQUIRED if not (staged / name).is_file()]
        if missing_staged:
            fail("staged copy is incomplete: " + ", ".join(missing_staged))
        (staged / "location.conf").write_text(rendered, encoding="utf-8", newline="\n")
        run(["nginx", "-t"])  # Existing include remains untouched at this point.
        if APP_DIR.exists():
            shutil.copytree(APP_DIR, old_app, symlinks=True)
        if LOCATION.exists():
            shutil.copy2(LOCATION, old_location)
        if DROPIN.exists():
            old_dropin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copy2(DROPIN, old_dropin)
        if APP_DIR.exists():
            APP_DIR.rename(old_app.with_name("app.previous"))
        staged.rename(APP_DIR)
        app_moved = True
        candidate = LOCATION.with_suffix(".new")
        candidate.write_text(rendered, encoding="utf-8", newline="\n")
        os.replace(candidate, LOCATION)
        location_installed = True
        DROPIN.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        dropin_temp = DROPIN.with_suffix(".new")
        dropin_temp.write_text("[Service]\nEnvironmentFile=-/etc/chazheju/oauth.env\n", encoding="ascii", newline="\n")
        os.replace(dropin_temp, DROPIN)
        dropin_installed = True
        run(["nginx", "-t"])
        run(["systemctl", "daemon-reload"])
        run(["systemctl", "restart", "chazheju-search.service"])
        run(["systemctl", "is-active", "--quiet", "chazheju-search.service"])
        run(["nginx", "-s", "reload"])
        wait_for_health()
        print(f"release complete; backup saved at {backup}")
        shutil.rmtree(old_app.with_name("app.previous"), ignore_errors=True)
        return 0
    except Exception as exc:
        print(f"release failed, restoring previous installation: {exc}", file=sys.stderr)
        try:
            if staged.exists():
                shutil.rmtree(staged)
            previous = old_app.with_name("app.previous")
            if app_moved:
                restore_path(previous, APP_DIR)
            if location_installed:
                restore_path(old_location, LOCATION)
            if dropin_installed:
                restore_path(old_dropin, DROPIN)
            run(["systemctl", "daemon-reload"], check=False)
            run(["systemctl", "restart", "chazheju-search.service"], check=False)
            run(["nginx", "-t"], check=False)
            run(["nginx", "-s", "reload"], check=False)
        except Exception as rollback_error:
            print(f"rollback also failed: {rollback_error}", file=sys.stderr)
        return 1
    finally:
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"release aborted: {exc}", file=sys.stderr)
        raise SystemExit(1)

