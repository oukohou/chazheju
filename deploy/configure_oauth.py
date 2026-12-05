"""Configure the deployment interactively, or via the stdin of a private SSH channel."""
import argparse
import getpass
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stdin-for-app", metavar="APP_ID",
                        help="read one App Key line from a private non-interactive pipe")
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("Run as the deployment administrator.")
    if args.stdin_for_app is None:
        if not sys.stdin.isatty():
            sys.exit("An interactive terminal is required.")
        app_id = input("Zhihu App ID: ").strip()
        key = getpass.getpass("Zhihu OAuth App Key (hidden): ").strip()
    else:
        if sys.stdin.isatty():
            sys.exit("Pipe the App Key through private standard input.")
        app_id = args.stdin_for_app
        key = sys.stdin.readline(1024).rstrip("\r\n")
    if not all(value and value.isascii() and value.isprintable() for value in (app_id, key)):
        sys.exit("Both values must be nonempty printable ASCII.")
    destination = Path("/etc/chazheju/oauth.env")
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    def quoted(value):
        return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
    with tempfile.NamedTemporaryFile("w", encoding="ascii", dir=destination.parent, delete=False) as f:
        temporary = Path(f.name)
        f.write("ZHIHU_OAUTH_APP_ID=" + quoted(app_id) + "\n")
        f.write("ZHIHU_OAUTH_APP_KEY=" + quoted(key) + "\n")
        f.write("ZHIHU_OAUTH_REDIRECT_URI=https://43.138.157.241/chazheju/auth/callback\n")
    try:
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    subprocess.run(["systemctl", "restart", "chazheju-search.service"], check=True)
    print("Settings saved. Sign in on the project page to verify the registered app.")


if __name__ == "__main__":
    main()
