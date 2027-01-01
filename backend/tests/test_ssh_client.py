"""Client SSH contro un server Paramiko reale in-process.

I guasti che contano (comando appeso, output oltre la finestra SSH, connessione
caduta a meta') dipendono dal protocollo: con un mock non si riprodurrebbero.
"""
from __future__ import annotations

import socket
import threading
import time

import paramiko
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models  # noqa: F401 - registra i modelli su Base.metadata
from app.core.config import get_settings
from app.db.base import Base
from app.models.command_audit_log import CommandAuditLog
from app.models.device import Device
from app.services import command_service
from app.ssh import allowlist
from app.ssh import client as ssh_client
from app.ssh.client import SSHClient, SSHError, SSHTarget

BIG = 5 * 1024 * 1024  # oltre la finestra SSH predefinita di Paramiko (2 MB)


class _Server(paramiko.ServerInterface):
    def __init__(self, transport: paramiko.Transport, received: list[str]) -> None:
        self.transport = transport
        self.received = received

    def check_auth_publickey(self, username, key):
        return paramiko.AUTH_SUCCESSFUL

    def get_allowed_auths(self, username):
        return "publickey"

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_exec_request(self, channel, command):
        cmd = command.decode()
        self.received.append(cmd)
        threading.Thread(target=self._reply, args=(channel, cmd), daemon=True).start()
        return True

    def _reply(self, channel, cmd: str) -> None:
        time.sleep(0.05)  # lascia partire la conferma dell'exec prima della risposta
        if cmd == "hang":
            return
        if cmd in ("drop", allowlist.PRIVILEGED_COMMANDS["reboot"]):
            self.transport.close()
            return
        channel.sendall(b"x" * BIG if cmd == "big" else b"ciao")
        channel.send_exit_status(0)
        channel.close()


@pytest.fixture()
def server(tmp_path, monkeypatch):
    """Avvia il server SSH. Ritorna (target, comandi ricevuti)."""
    monkeypatch.setattr(get_settings(), "ssh_tofu_path", str(tmp_path / "known_hosts"))
    key_path = tmp_path / "id_test"
    paramiko.RSAKey.generate(2048).write_private_key_file(str(key_path))
    host_key = paramiko.RSAKey.generate(2048)
    listener = socket.create_server(("127.0.0.1", 0))
    received: list[str] = []
    transports: list[paramiko.Transport] = []

    def accept() -> None:
        while True:
            try:
                sock, _ = listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(sock)
            transports.append(transport)
            transport.add_server_key(host_key)
            transport.start_server(server=_Server(transport, received), event=threading.Event())

    threading.Thread(target=accept, daemon=True).start()
    yield SSHTarget("127.0.0.1", listener.getsockname()[1], "pi", str(key_path)), received
    listener.close()
    for transport in transports:
        transport.close()


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


def _device(db, target: SSHTarget, port: int | None = None) -> Device:
    device = Device(
        id="pi1",
        name="Pi 1",
        hostname="pi1",
        ip_vpn=target.host,
        luogo_id="casa",
        ssh_username=target.username,
        ssh_port=port or target.port,
        ssh_key_path=target.key_path,
    )
    db.add(device)
    db.commit()
    return device


def test_run_many_returns_all_results(server):
    target, _ = server
    results = SSHClient(target).run_many({"a": "uno", "b": "due"})
    assert [(r.ok, r.stdout) for r in results.values()] == [(True, "ciao")] * 2


def test_large_output_does_not_deadlock(server):
    target, _ = server
    result = SSHClient(target).run("big", timeout=20)
    assert result.ok and len(result.stdout) == BIG


def test_hung_command_aborts_run_many(server, monkeypatch):
    """Un device bloccato deve costare un timeout, non fermare il ciclo per sempre."""
    monkeypatch.setattr(ssh_client, "READONLY_TIMEOUT", 0.5)
    target, received = server
    with pytest.raises(SSHError, match="non risponde"):
        SSHClient(target).run_many({"a": "ok", "b": "hang", "c": "mai"})
    assert received == ["ok", "hang"]


def test_dropped_connection_is_an_unknown_outcome_not_a_crash(server):
    target, _ = server
    assert SSHClient(target).run("drop").exit_code == -1


def test_reboot_success_when_connection_drops_after_sending(server, db):
    target, received = server
    result = command_service.run_command(db, _device(db, target), "reboot")
    assert result.status == "success"
    assert received == [allowlist.PRIVILEGED_COMMANDS["reboot"]]


def test_reboot_error_when_device_was_never_reached(server, db):
    """Prima un reboot verso un device spento risultava riuscito."""
    target, _ = server
    with socket.create_server(("127.0.0.1", 0)) as s:
        closed_port = s.getsockname()[1]
    result = command_service.run_command(db, _device(db, target, closed_port), "reboot")
    assert result.status == "error"
    assert db.query(CommandAuditLog).one().status == "error"


def test_service_states_uses_one_connection_and_rejects_bad_names(server, db):
    target, received = server
    states = command_service.service_states(_device(db, target), ["ssh", "a;reboot"])
    assert states == {"ssh": "ciao", "a;reboot": "errore: Nome servizio non valido"}
    assert received == ["/bin/systemctl is-active ssh"]


def test_changed_host_key_is_refused_with_a_clear_message(server, tmp_path):
    target, received = server
    old_key = paramiko.RSAKey.generate(2048)
    known = paramiko.HostKeys()
    known.add(f"[{target.host}]:{target.port}", old_key.get_name(), old_key)
    known.save(str(tmp_path / "known_hosts"))
    with pytest.raises(SSHError, match="reinstallato") as err:
        SSHClient(target).run("ok")
    assert old_key.get_base64() not in str(err.value)
    assert received == []
