"""Secure credential storage using OS vault (Windows Credential Manager / macOS Keychain).

Provides a clean memory-only fallback if no verified keyring backend is available.
API keys are never logged, persisted to settings files, or written to artifacts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .config import PROVIDER_CATALOG, SERVICE_NAME


@dataclass(frozen=True)
class KeyringStatus:
    available: bool
    backend_name: str
    detail: str


class CredentialStore:
    """Hybrid OS-vault + memory-only API key store."""

    def __init__(self) -> None:
        self._memory_keys: dict[str, str] = {}
        self._keyring_mod = None
        self._verified_backend: KeyringStatus | None = None

    def _load_keyring(self):
        if self._keyring_mod is not None:
            return self._keyring_mod
        try:
            import keyring  # type: ignore

            self._keyring_mod = keyring
            return keyring
        except Exception:
            return None

    def inspect_backend(self) -> KeyringStatus:
        """Check whether a real OS credential vault backend is available."""
        kr = self._load_keyring()
        if kr is None:
            self._verified_backend = KeyringStatus(
                available=False,
                backend_name="none",
                detail="keyring package unavailable; memory-only storage active",
            )
            return self._verified_backend
        try:
            backend = kr.get_keyring()
            cls_name = f"{backend.__class__.__module__}.{backend.__class__.__name__}"
            low = cls_name.lower()
            insecure = any(tag in low for tag in ("fail", "null", "plaintext", "chainer"))
            if "chainer" in low:
                # Inspect inner backends when keyring uses ChainerBackend
                sub = getattr(backend, "backends", [])
                real = [
                    b for b in sub if not any(t in b.__class__.__name__.lower() for t in ("fail", "null", "plaintext"))
                ]
                if real:
                    cls_name = real[0].__class__.__name__
                    insecure = False
            if insecure:
                status = KeyringStatus(
                    available=False,
                    backend_name=cls_name,
                    detail="No secure OS keyring backend detected; using memory-only entry",
                )
            else:
                status = KeyringStatus(
                    available=True,
                    backend_name=cls_name,
                    detail=f"OS credential vault ready ({cls_name})",
                )
            self._verified_backend = status
            return status
        except Exception as exc:
            status = KeyringStatus(
                available=False,
                backend_name="error",
                detail=f"Keyring check failed ({type(exc).__name__}); using memory-only entry",
            )
            self._verified_backend = status
            return status

    def _entry_name(self, provider: str) -> str:
        return f"api_key:{provider.strip().lower()}"

    def set_key(self, provider: str, api_key: str, memory_only: bool = False) -> tuple[bool, str]:
        """Store an API key in the OS vault or memory only."""
        prov = provider.strip().lower()
        clean = (api_key or "").strip()
        if not clean:
            return False, "API key is empty"
        self._memory_keys[prov] = clean
        if memory_only:
            return True, "Stored in memory only (cleared when app closes)"
        status = self.inspect_backend()
        if not status.available:
            return True, f"Vault unavailable; kept in memory only ({status.backend_name})"
        kr = self._load_keyring()
        try:
            kr.set_password(SERVICE_NAME, self._entry_name(prov), clean)
            return True, f"Saved securely in {status.backend_name}"
        except Exception as exc:
            return True, f"Vault write failed ({type(exc).__name__}); kept in memory only"

    def get_key(self, provider: str) -> str | None:
        """Resolve an API key: memory override -> OS vault -> environment variable."""
        prov = provider.strip().lower()
        if prov in self._memory_keys and self._memory_keys[prov]:
            return self._memory_keys[prov]
        kr = self._load_keyring()
        if kr is not None:
            status = self._verified_backend or self.inspect_backend()
            if status.available:
                try:
                    val = kr.get_password(SERVICE_NAME, self._entry_name(prov))
                    if val:
                        return val.strip()
                except Exception:
                    pass
        env_var = PROVIDER_CATALOG.get(prov, {}).get("key_env", "")
        if env_var:
            val = os.environ.get(env_var, "").strip()
            if val:
                return val
        return None

    def key_source(self, provider: str) -> str:
        """Describe where the active key comes from without exposing its value."""
        prov = provider.strip().lower()
        if prov == "demo":
            return "not-needed"
        if prov in self._memory_keys and self._memory_keys[prov]:
            return "memory"
        kr = self._load_keyring()
        if kr is not None:
            status = self._verified_backend or self.inspect_backend()
            if status.available:
                try:
                    if kr.get_password(SERVICE_NAME, self._entry_name(prov)):
                        return "vault"
                except Exception:
                    pass
        env_var = PROVIDER_CATALOG.get(prov, {}).get("key_env", "")
        if env_var and os.environ.get(env_var, "").strip():
            return f"env:{env_var}"
        return "missing"

    def delete_key(self, provider: str) -> None:
        """Delete a key from both memory and the OS vault."""
        prov = provider.strip().lower()
        self._memory_keys.pop(prov, None)
        kr = self._load_keyring()
        if kr is not None:
            try:
                kr.delete_password(SERVICE_NAME, self._entry_name(prov))
            except Exception:
                pass

    def all_known_secrets(self) -> list[str]:
        """Return currently loaded secret strings strictly for log redaction."""
        secrets = list(self._memory_keys.values())
        for prov in PROVIDER_CATALOG:
            val = self.get_key(prov)
            if val:
                secrets.append(val)
        return [s for s in set(secrets) if len(s) >= 4]
