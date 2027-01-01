"""Configurazione applicativa caricata da variabili d'ambiente.

Usa pydantic-settings per validare e tipizzare le impostazioni.
Le stesse variabili sono documentate in `.env.example`.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Impostazioni globali dell'applicazione."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        # Il default protegge anche "settings_", usato da settings_encryption_key.
        protected_namespaces=("model_",),
    )

    # Applicazione
    app_name: str = Field(default="Raspberry Dashboard")
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Database
    database_url: str = Field(default="sqlite:////data/raspberry_dashboard.db")

    # SSH / configurazione device
    ssh_keys_dir: str = Field(default="/secrets/ssh")
    devices_config_path: str = Field(default="/config/devices.yaml")
    # Timeout (secondi) per connessione TCP/SSH.
    ssh_connect_timeout: float = Field(default=8.0)
    # Path opzionale a un file known_hosts. Se presente, l'host key viene verificato.
    ssh_known_hosts_path: str = Field(default="")
    # Se True e known_hosts non e' disponibile, aggiunge automaticamente l'host key
    # (TOFU). Comodo per MVP su VPN privata; disattivare in ambienti piu' esposti.
    ssh_auto_add_host_keys: bool = Field(default=True)
    # TOFU persistente: file dove salvare la host key al primo contatto (usato quando
    # ssh_known_hosts_path e' vuoto e ssh_auto_add_host_keys e' True). Le connessioni
    # successive con una host key diversa vengono rifiutate. Se la cartella non e'
    # scrivibile si ricade su AutoAddPolicy (nessuna verifica) con un avviso nel log.
    ssh_tofu_path: str = Field(default="/data/known_hosts")

    # Auth (placeholder in Fase 1, usato nelle fasi successive)
    jwt_secret_key: str = Field(default="CHANGE_ME")
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=60)
    admin_username: str = Field(default="admin")
    admin_password: str = Field(default="CHANGE_ME")

    # CORS
    cors_origins: str = Field(default="http://localhost:5173")

    # Scheduler
    metrics_interval_seconds: int = Field(default=60)

    # Notifiche Telegram degli alert: attive solo se entrambi i valori sono impostati.
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    # Chiave Fernet che cifra nel DB i segreti salvati dalle Impostazioni. Separata da
    # JWT_SECRET_KEY: cambiare quella non deve rendere illeggibile il token.
    settings_encryption_key: str = Field(default="")

    # Rate limiting endpoint di comando (richieste al minuto per client IP).
    command_rate_limit_per_minute: int = Field(default=10)

    # Shell web interattiva (WebSocket + SSH PTY).
    # ATTENZIONE: consente comandi arbitrari sul device. Riservata agli admin,
    # sottoposta ad audit e disattivabile globalmente.
    shell_enabled: bool = Field(default=True)
    # Durata massima di una sessione shell (secondi), poi viene chiusa.
    shell_session_timeout_seconds: float = Field(default=1800.0)
    # Chiusura automatica dopo inattivita' (nessun I/O) in secondi.
    shell_idle_timeout_seconds: float = Field(default=300.0)
    # Numero massimo di sessioni shell concorrenti (intero processo).
    shell_max_sessions: int = Field(default=3)
    # Aperture di sessione shell consentite al minuto, per utente.
    shell_rate_limit_per_minute: int = Field(default=5)

    @property
    def cors_origins_list(self) -> list[str]:
        """Ritorna le origini CORS come lista."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def validate_security_settings(s: Settings) -> None:
    """Rifiuta l'avvio con segreti di default o placeholder (JWT forgiabile).

    Solleva RuntimeError. `admin` come password resta ammessa solo in development
    (e' il login di run-local).
    """
    problemi: list[str] = []
    if s.jwt_secret_key.upper().startswith("CHANGE_ME") or len(s.jwt_secret_key) < 16:
        problemi.append("JWT_SECRET_KEY e' un placeholder o ha meno di 16 caratteri")
    if s.admin_password.upper().startswith("CHANGE_ME"):
        problemi.append("ADMIN_PASSWORD e' un placeholder")
    elif s.environment != "development" and s.admin_password == "admin":
        problemi.append("ADMIN_PASSWORD='admin' non e' ammessa fuori da development")
    if problemi:
        raise RuntimeError("Configurazione insicura: " + "; ".join(problemi) + ". Imposta .env.")


@lru_cache
def get_settings() -> Settings:
    """Ritorna un'istanza cache-ata delle impostazioni."""
    return Settings()
