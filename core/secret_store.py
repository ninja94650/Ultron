"""OS-backed storage for ULTRON provider API credentials.

On Windows, python-keyring uses the Windows Credential Manager backend.
Environment variables take precedence for development and CI. If no secure
keyring backend is available, reads fall back to the environment and writes
fail closed instead of storing secrets in plaintext.
"""

from __future__ import annotations

import argparse
import getpass
import os
from typing import Any

try:
    import keyring
except ImportError:  # pragma: no cover - optional during source-only use
    keyring = None  # type: ignore[assignment]

SERVICE_NAME = "ULTRON"
SECRET_NAMES = (
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GROQ_API_KEY",
    "CLOUD_API_KEY",
)


class SecretStoreUnavailable(RuntimeError):
    """No secure OS credential backend is available."""


def _secure_backend() -> Any | None:
    if keyring is None:
        return None
    try:
        backend = keyring.get_keyring()
        if float(getattr(backend, "priority", 0)) <= 0:
            return None
        return backend
    except Exception:
        return None


def get_secret(name: str) -> str:
    """Read a provider secret from the environment first, then OS keyring."""
    env_value = os.getenv(name, "").strip()
    if env_value:
        return env_value
    if name not in SECRET_NAMES:
        return ""
    backend = _secure_backend()
    if backend is None:
        return ""
    try:
        return (keyring.get_password(SERVICE_NAME, name) or "").strip()
    except Exception:
        return ""


def set_secret(name: str, value: str) -> None:
    """Store a provider key in the secure OS keyring; never use plaintext fallback."""
    if name not in SECRET_NAMES:
        raise ValueError(f"Unsupported credential name: {name}")
    if not value or not value.strip():
        raise ValueError("Credential cannot be empty.")
    if _secure_backend() is None:
        raise SecretStoreUnavailable(
            "No secure OS keyring backend is available. On Windows, install keyring and use Windows Credential Manager."
        )
    try:
        keyring.set_password(SERVICE_NAME, name, value.strip())
    except Exception:
        raise SecretStoreUnavailable("The OS credential manager could not save this credential.") from None


def delete_secret(name: str) -> bool:
    """Delete a keyring entry; environment variables are never modified."""
    if name not in SECRET_NAMES:
        raise ValueError(f"Unsupported credential name: {name}")
    if _secure_backend() is None:
        raise SecretStoreUnavailable("No secure OS keyring backend is available.")
    try:
        keyring.delete_password(SERVICE_NAME, name)
        return True
    except Exception as exc:
        # Missing entries are treated as already deleted.
        if type(exc).__name__ in {"PasswordDeleteError", "CredentialNotFound"}:
            return False
        raise SecretStoreUnavailable("The OS credential manager could not delete this credential.") from None


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage ULTRON provider keys in the OS credential manager.")
    sub = parser.add_subparsers(dest="command", required=True)
    set_parser = sub.add_parser("set", help="securely store a provider API key")
    set_parser.add_argument("name", choices=SECRET_NAMES)
    delete_parser = sub.add_parser("delete", help="delete a provider API key")
    delete_parser.add_argument("name", choices=SECRET_NAMES)
    sub.add_parser("list", help="show configured key names without revealing values")
    args = parser.parse_args()

    try:
        if args.command == "set":
            value = getpass.getpass(f"Enter {args.name}: ")
            set_secret(args.name, value)
            print(f"Saved {args.name} in the OS credential manager.")
        elif args.command == "delete":
            delete_secret(args.name)
            print(f"Deleted {args.name} from the OS credential manager.")
        else:
            for name in SECRET_NAMES:
                source = "environment" if os.getenv(name, "").strip() else (
                    "OS keyring" if get_secret(name) else "not configured"
                )
                print(f"{name}: {source}")
    except (SecretStoreUnavailable, ValueError) as exc:
        print(str(exc))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
