"""Token storage for OpenAI Codex ChatGPT OAuth.

At-rest encryption via AES-256-GCM, keyed from machine identity, with
in-memory zeroization on logout.

Requires ``cryptography`` — caller (``__init__.py``) checks availability
before importing this module.
"""

from __future__ import annotations

import gc
import hashlib
import json
import os
import socket
import subprocess  # nosec: only called for macOS machine-id, not user input
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CODEX_PROVIDER_ID = "openai-codex"
AUTH_FILE = Path(os.environ.get("KNOT_HARNESS_CONFIG_DIR", Path.home() / ".knot-harness")) / "auth.json"
CODEX_CLI_AUTH_FILE = Path.home() / ".codex" / "auth.json"

# Encrypted-file magic header (5 bytes + newline = 6 bytes).
AUTH_MAGIC = b"CLXC1\n"

# Fixed domain salt for key derivation.
_KEY_SALT = b"clawcodex-auth-v1"

# AES-256-GCM parameter sizes (in bytes).
_NONCE_SIZE = 12
_TAG_SIZE = 16

# Size of the scrub buffer used for zeroization (4 KiB typical page).
_SCRUB_CHUNK = 4096

# Module-level mutable buffer for intermediate plaintext.
_plaintext_buf: bytearray | None = None

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class CodexOAuthTokens:
    access_token: str
    refresh_token: str
    expires_at: float | None = None
    token_type: str = "Bearer"
    scope: str | None = None

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= time.time()

    def is_expiring(self, skew_seconds: int = 120) -> bool:
        return self.expires_at is not None and self.expires_at <= time.time() + skew_seconds


@dataclass
class CodexAuthRecord:
    tokens: CodexOAuthTokens
    auth_mode: str = "chatgpt"
    last_refresh: float | None = None
    source: str = "knot-harness"


# ---------------------------------------------------------------------------
# Key derivation
# ---------------------------------------------------------------------------


def _derive_key() -> bytes:
    raw = _get_machine_id_bytes()
    return hashlib.sha256(raw + _KEY_SALT).digest()


def _get_machine_id_bytes() -> bytes:
    mid = Path("/etc/machine-id")
    if mid.is_file():
        try:
            return mid.read_bytes().strip()
        except OSError:
            pass
    try:
        result = subprocess.run(  # nosec
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            capture_output=True,
            timeout=5,
        )
        if result.returncode == 0:
            import re
            m = re.search(rb'"IOPlatformUUID" = "([^"]+)"', result.stdout)
            if m:
                return m.group(1)
    except Exception:
        pass
    host = socket.gethostname().encode("utf-8", errors="replace")
    home = str(Path.home()).encode("utf-8", errors="replace")
    return host + b"|" + home


# ---------------------------------------------------------------------------
# AES-256-GCM encrypt / decrypt
# ---------------------------------------------------------------------------


def _encrypt(data: dict[str, Any]) -> bytes:
    key = _derive_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(_NONCE_SIZE)
    plaintext = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
    ct_with_tag = aesgcm.encrypt(nonce, plaintext, None)
    return AUTH_MAGIC + nonce + ct_with_tag


def _decrypt(raw: bytes) -> dict[str, Any] | None:
    if not raw.startswith(AUTH_MAGIC):
        return None
    key = _derive_key()
    aesgcm = AESGCM(key)
    payload = raw[len(AUTH_MAGIC):]
    nonce = payload[:_NONCE_SIZE]
    ct_with_tag = payload[_NONCE_SIZE:]
    try:
        plaintext = aesgcm.decrypt(nonce, ct_with_tag, None)
    except Exception:
        return None
    return json.loads(plaintext)


# ---------------------------------------------------------------------------
# Zeroization helpers
# ---------------------------------------------------------------------------


def _zero_bytearray(buf: bytearray | None) -> None:
    if buf is None:
        return
    view = memoryview(buf)
    n = len(buf)
    written = 0
    while written < n:
        chunk = min(_SCRUB_CHUNK, n - written)
        view[written: written + chunk] = b"\x00" * chunk
        written += chunk
    view.release()


def _scrub_path(path: Path, passes: int = 3) -> None:
    if not path.exists():
        return
    if os.name == "nt":
        path.unlink(missing_ok=True)
        return
    size = path.stat().st_size
    for _ in range(passes):
        try:
            with open(path, "wb") as f:
                f.write(os.urandom(size))
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            break
    path.unlink(missing_ok=True)


def zeroize_auth() -> None:
    global _plaintext_buf
    _zero_bytearray(_plaintext_buf)
    _plaintext_buf = None
    gc.collect()


def logout() -> None:
    _scrub_path(AUTH_FILE)
    zeroize_auth()


def zeroize_token_objects(*records: CodexAuthRecord | CodexOAuthTokens | dict[str, Any]) -> None:
    for rec in records:
        if isinstance(rec, CodexOAuthTokens):
            rec.access_token = ""
            rec.refresh_token = ""
            rec.expires_at = None
            rec.token_type = ""
            rec.scope = None
        elif isinstance(rec, CodexAuthRecord):
            zeroize_token_objects(rec.tokens)
            rec.auth_mode = ""
            rec.source = ""
        elif isinstance(rec, dict):
            rec.clear()


# ---------------------------------------------------------------------------
# JSON read / write (encrypted)
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> dict[str, Any]:
    global _plaintext_buf
    if not path.exists():
        return {}
    raw = path.read_bytes()
    data = _decrypt(raw)
    if data is not None:
        return data
    try:
        plain = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {}
    _plaintext_buf = bytearray(plain, "utf-8")
    try:
        parsed = json.loads(plain)
    except Exception:
        _zero_bytearray(_plaintext_buf)
        _plaintext_buf = None
        return {}
    _zero_bytearray(_plaintext_buf)
    _plaintext_buf = None
    return parsed if isinstance(parsed, dict) else {}


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encrypted = _encrypt(data)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(encrypted)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        if os.name != "nt":
            os.chmod(path, 0o600)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_auth_file() -> Path:
    return AUTH_FILE


def read_codex_tokens(path: Path | None = None) -> CodexAuthRecord | None:
    auth_path = path or AUTH_FILE
    state = _read_json(auth_path).get("providers", {}).get(CODEX_PROVIDER_ID)
    if not isinstance(state, dict):
        return None
    tokens = _tokens_from_mapping(state.get("tokens"))
    if tokens is None:
        return None
    return CodexAuthRecord(
        tokens=tokens,
        auth_mode=str(state.get("auth_mode") or "chatgpt"),
        last_refresh=_optional_float(state.get("last_refresh")),
        source=str(state.get("source") or "knot-harness"),
    )


def save_codex_tokens(
    tokens: CodexOAuthTokens | dict[str, Any],
    *,
    path: Path | None = None,
    source: str = "knot-harness",
) -> None:
    auth_path = path or AUTH_FILE
    token_obj = tokens if isinstance(tokens, CodexOAuthTokens) else _tokens_from_mapping(tokens)
    if token_obj is None:
        raise ValueError("Codex tokens must include access_token and refresh_token")
    data = _read_json(auth_path)
    providers = data.setdefault("providers", {})
    providers[CODEX_PROVIDER_ID] = {
        "auth_mode": "chatgpt",
        "tokens": {k: v for k, v in asdict(token_obj).items() if v is not None},
        "last_refresh": time.time(),
        "source": source,
    }
    _atomic_write_json(auth_path, data)


def delete_codex_tokens(path: Path | None = None) -> None:
    auth_path = path or AUTH_FILE
    data = _read_json(auth_path)
    providers = data.get("providers")
    if isinstance(providers, dict):
        providers.pop(CODEX_PROVIDER_ID, None)
    _atomic_write_json(auth_path, data)


def import_codex_cli_tokens(
    *,
    source_path: Path | None = None,
    destination_path: Path | None = None,
) -> CodexOAuthTokens | None:
    src = source_path or CODEX_CLI_AUTH_FILE
    if not src.exists():
        return None
    try:
        legacy = json.loads(src.read_text(encoding="utf-8"))
    except Exception:
        return None
    tokens = _tokens_from_mapping(legacy.get("tokens"))
    if tokens is None or tokens.is_expired:
        return None
    save_codex_tokens(tokens, path=destination_path, source="codex-cli")
    return tokens


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _tokens_from_mapping(value: Any) -> CodexOAuthTokens | None:
    if not isinstance(value, dict):
        return None
    access_token = value.get("access_token")
    refresh_token = value.get("refresh_token")
    if not isinstance(access_token, str) or not access_token.strip():
        return None
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        return None
    token_type = value.get("token_type")
    scope = value.get("scope")
    return CodexOAuthTokens(
        access_token=access_token.strip(),
        refresh_token=refresh_token.strip(),
        expires_at=_optional_float(value.get("expires_at")),
        token_type=token_type if isinstance(token_type, str) and token_type else "Bearer",
        scope=scope if isinstance(scope, str) else None,
    )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None