"""Run Hearth: `uv run python -m hearth`."""

import socket

import uvicorn

from .config import load_settings


def main() -> None:
    settings = load_settings()
    host = socket.gethostname().removesuffix(".local")
    print(f"Hearth on http://{host}.local:{settings.port}  (this machine: http://localhost:{settings.port})")
    uvicorn.run("hearth.app:create_app", factory=True, host=settings.host, port=settings.port,
                proxy_headers=False, log_level="info")


if __name__ == "__main__":
    main()
