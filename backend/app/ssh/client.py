"""Client SSH basato su Paramiko.

Usa SOLO autenticazione a chiave: nessuna password viene mai gestita o
memorizzata. Supporta l'esecuzione di piu' comandi su un'unica connessione
per efficienza durante la raccolta metriche.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass

import paramiko

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Attesa massima (secondi) senza output da un comando read-only. I comandi
# privilegiati non hanno timeout: interrompere apt o docker a meta' lascerebbe
# processi orfani sul device.
READONLY_TIMEOUT = 20.0

# Keepalive SSH: se il device sparisce a comando in corso il traffico non
# confermato fa cadere la connessione, invece di lasciarla appesa per sempre.
_KEEPALIVE_SECONDS = 30

# Errori possibili a connessione gia' stabilita (timeout incluso: e' un OSError).
_EXEC_ERRORS = (paramiko.SSHException, OSError, EOFError)


class SSHError(Exception):
    """Errore generico durante l'operazione SSH."""


def _describe(exc: BaseException) -> str:
    """Testo leggibile di un errore (i timeout di socket hanno messaggio vuoto)."""
    if isinstance(exc, TimeoutError):
        return "il comando non risponde (timeout)"
    return str(exc) or type(exc).__name__


_TOFU_LOCK = threading.Lock()
_tofu_warned = False


def _tofu_usable(path: str) -> bool:
    """True se il file TOFU e' scrivibile (cartella esistente e scrivibile)."""
    folder = os.path.dirname(path) or "."
    return os.path.isdir(folder) and os.access(folder, os.W_OK)


def _warn_tofu_unavailable(path: str) -> None:
    global _tofu_warned
    if not _tofu_warned:
        _tofu_warned = True
        logger.warning(
            "TOFU SSH non disponibile (%r non scrivibile): le host key NON vengono verificate. "
            "Imposta SSH_TOFU_PATH o SSH_KNOWN_HOSTS_PATH.",
            path,
        )


class _PersistentTofuPolicy(paramiko.MissingHostKeyPolicy):
    """Salva la host key al primo contatto; le connessioni successive la verificano."""

    def __init__(self, path: str) -> None:
        self.path = path

    def missing_host_key(self, client, hostname, key) -> None:  # noqa: ANN001 - firma paramiko
        logger.warning("Nuova host key per %s (%s): salvata (TOFU).", hostname, key.get_name())
        with _TOFU_LOCK:
            # rilegge il file: altri thread potrebbero aver aggiunto host nel frattempo
            keys = paramiko.HostKeys()
            if os.path.exists(self.path):
                keys.load(self.path)
            keys.add(hostname, key.get_name(), key)
            keys.save(self.path)
        client._host_keys.add(hostname, key.get_name(), key)


@dataclass
class SSHResult:
    """Risultato dell'esecuzione di un comando remoto."""

    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


@dataclass
class SSHTarget:
    """Parametri di connessione a un Raspberry."""

    host: str
    port: int
    username: str
    key_path: str


class SSHClient:
    """Wrapper minimale attorno a Paramiko per eseguire comandi via chiave SSH."""

    def __init__(self, target: SSHTarget, timeout: float | None = None) -> None:
        settings = get_settings()
        self.target = target
        self.timeout = timeout if timeout is not None else settings.ssh_connect_timeout
        self._settings = settings

    def _build_client(self) -> paramiko.SSHClient:
        """Crea e connette un client Paramiko applicando la host key policy."""
        if not os.path.exists(self.target.key_path):
            raise SSHError(
                f"Chiave SSH non trovata: {self.target.key_path}. "
                "Controlla il volume secrets/ssh e i key_path in devices.yaml."
            )

        client = paramiko.SSHClient()

        known_hosts = self._settings.ssh_known_hosts_path
        if known_hosts and os.path.exists(known_hosts):
            client.load_host_keys(known_hosts)
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
        elif self._settings.ssh_auto_add_host_keys:
            tofu = self._settings.ssh_tofu_path
            if tofu and _tofu_usable(tofu):
                # TOFU persistente: la prima host key vista viene salvata, poi una chiave
                # diversa fa fallire la connessione (BadHostKeyException).
                with _TOFU_LOCK:
                    if os.path.exists(tofu):
                        client.load_host_keys(tofu)
                client.set_missing_host_key_policy(_PersistentTofuPolicy(tofu))
            else:
                _warn_tofu_unavailable(tofu)
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        else:
            client.set_missing_host_key_policy(paramiko.RejectPolicy())

        try:
            client.connect(
                hostname=self.target.host,
                port=self.target.port,
                username=self.target.username,
                key_filename=self.target.key_path,
                timeout=self.timeout,
                banner_timeout=self.timeout,
                auth_timeout=self.timeout,
                allow_agent=False,
                look_for_keys=False,
            )
        except paramiko.BadHostKeyException as exc:
            client.close()
            raise SSHError(
                f"La host key SSH di {self.target.host} è cambiata: connessione rifiutata. "
                "Se il device è stato reinstallato, rimuovi la sua riga dal file known_hosts "
                "della dashboard; altrimenti qualcuno potrebbe intercettare la connessione."
            ) from exc
        except Exception as exc:  # paramiko/socket errors
            client.close()
            raise SSHError(
                f"Connessione SSH fallita verso {self.target.host}: {exc}"
            ) from exc

        client.get_transport().set_keepalive(_KEEPALIVE_SECONDS)
        return client

    @staticmethod
    def _collect(stdout, stderr, timeout: float | None) -> SSHResult:
        """Legge l'esito di un comando gia' avviato."""
        # Gli stream vanno letti PRIMA dell'exit code: con un output piu' grande
        # della finestra SSH il comando remoto resterebbe bloccato in scrittura.
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        # recv_exit_status() ignora il timeout del canale: lo si applica qui.
        if not stdout.channel.status_event.wait(timeout):
            raise TimeoutError
        return SSHResult(stdout.channel.recv_exit_status(), out, err)

    @classmethod
    def _exec(
        cls, client: paramiko.SSHClient, command: str, timeout: float | None = None
    ) -> SSHResult:
        _stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        return cls._collect(stdout, stderr, timeout)

    def run(self, command: str, timeout: float | None = None) -> SSHResult:
        """Esegue un singolo comando sul device remoto.

        Solleva SSHError solo se la connessione non viene stabilita. Se cade dopo
        l'invio del comando ritorna exit_code=-1: il comando puo' essere partito.
        """
        client = self._build_client()
        try:
            return self._exec(client, command, timeout)
        except _EXEC_ERRORS as exc:
            return SSHResult(exit_code=-1, stdout="", stderr=_describe(exc))
        finally:
            client.close()

    def run_many(self, commands: dict[str, str]) -> dict[str, SSHResult]:
        """Esegue piu' comandi read-only su un'unica connessione: {chiave: risultato}.

        Se la connessione cade o un comando non risponde solleva SSHError senza
        provare i restanti: un device bloccato non deve fermare il ciclo.
        """
        client = self._build_client()
        results: dict[str, SSHResult] = {}
        try:
            for key, command in commands.items():
                try:
                    results[key] = self._exec(client, command, READONLY_TIMEOUT)
                except _EXEC_ERRORS as exc:
                    raise SSHError(
                        f"Comando '{key}' interrotto su {self.target.host}: {_describe(exc)}"
                    ) from exc
            return results
        finally:
            client.close()

    def run_binary(self, command: str, allow_exit_codes: tuple[int, ...] = (0,)) -> bytes:
        """Esegue un comando e ritorna lo stdout GREZZO (bytes).

        Utile per stream binari (es. `tar -czf -`). Solleva SSHError se il
        comando termina con un exit code non incluso in `allow_exit_codes`.
        Lo stdout viene letto per intero PRIMA di controllare l'exit code, quindi
        i byte sono integri anche per gli exit code tollerati (es. tar exit=1,
        "file changed as we read it": l'archivio e' comunque valido).
        """
        client = self._build_client()
        try:
            stdin, stdout, stderr = client.exec_command(command)
            stdin.close()
            data = stdout.read()  # bytes fino a EOF
            exit_code = stdout.channel.recv_exit_status()
            if exit_code not in allow_exit_codes:
                err = stderr.read().decode("utf-8", errors="replace")
                raise SSHError(
                    f"Comando fallito su {self.target.host} (exit={exit_code}): "
                    f"{err.strip()}"
                )
            if exit_code != 0:
                err = stderr.read().decode("utf-8", errors="replace")
                logger.warning(
                    "Comando su %s terminato con exit=%d (tollerato): %s",
                    self.target.host,
                    exit_code,
                    err.strip(),
                )
            return data
        except _EXEC_ERRORS as exc:
            raise SSHError(
                f"Connessione interrotta con {self.target.host}: {_describe(exc)}"
            ) from exc
        finally:
            client.close()

    def run_with_input(self, command: str, data: bytes) -> SSHResult:
        """Esegue un comando inviando `data` (bytes) sullo stdin remoto.

        Utile per lo stream in ingresso (es. `tar -xzf -`).
        """
        client = self._build_client()
        try:
            stdin, stdout, stderr = client.exec_command(command)
            view = memoryview(data)
            chunk = 32768
            for i in range(0, len(view), chunk):
                stdin.write(view[i : i + chunk])
            stdin.flush()
            stdin.channel.shutdown_write()
            return self._collect(stdout, stderr, None)
        except _EXEC_ERRORS as exc:
            raise SSHError(
                f"Connessione interrotta con {self.target.host}: {_describe(exc)}"
            ) from exc
        finally:
            client.close()

    def open_shell(
        self, term: str = "xterm-256color", cols: int = 80, rows: int = 24
    ) -> tuple[paramiko.SSHClient, paramiko.Channel]:
        """Apre una shell interattiva con PTY e ritorna (client, channel).

        A differenza degli altri metodi, la connessione NON viene chiusa qui:
        il chiamante (shell_service) e' responsabile del ciclo di vita del
        canale e della chiusura del client tramite `close_shell`.

        SICUREZZA: questo canale consente comandi arbitrari sul device, quindi
        l'endpoint che lo usa deve essere riservato agli admin e sottoposto ad
        audit (vedi shell_service).
        """
        client = self._build_client()
        try:
            channel = client.invoke_shell(term=term, width=cols, height=rows)
            return client, channel
        except Exception as exc:  # paramiko/socket errors
            client.close()
            raise SSHError(
                f"Apertura shell SSH fallita verso {self.target.host}: {exc}"
            ) from exc

    @staticmethod
    def close_shell(client: paramiko.SSHClient, channel: paramiko.Channel) -> None:
        """Chiude in sicurezza canale e connessione di una shell interattiva."""
        try:
            channel.close()
        except Exception:  # noqa: BLE001 - best effort
            pass
        try:
            client.close()
        except Exception:  # noqa: BLE001 - best effort
            pass
