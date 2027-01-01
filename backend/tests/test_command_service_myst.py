"""Test della risoluzione dei comandi myst_start/stop/restart per device.

L'allowlist e' condivisa da tutta la flotta: alcuni Raspberry hanno Mysterium
nativo (systemd), altri containerizzato (Docker). Questi test verificano che
_resolve_myst_command_key scelga la variante corretta in base al flag
DeviceConfig.myst_docker, senza rompere i device che non lo hanno impostato.
"""
from __future__ import annotations

import io
import zipfile

import pytest

from app.core.config import get_settings
from app.models.device import Device
from app.schemas.command import CommandResult
from app.services import command_service, myst_service

_CONFIG_YAML = """
thresholds:
  temperature_celsius: 70
  disk_percent: 85
  ram_percent: 85
  cpu_percent: 90
  offline_after_failures: 3
luoghi:
  - id: casa_test
    name: "Casa Test"
    order: 1
    devices:
      - id: rpi-nativo
        name: "Nativo"
        hostname: "rpi-nativo"
        ip_vpn: "100.64.0.1"
        ssh:
          username: "pi"
          port: 22
          key_path: "${SSH_KEYS_DIR}/id_nativo"
        services: []
      - id: rpi-docker
        name: "Docker"
        hostname: "rpi-docker"
        ip_vpn: "100.64.0.2"
        ssh:
          username: "pi"
          port: 22
          key_path: "${SSH_KEYS_DIR}/id_docker"
        myst_docker: true
        myst_docker_udp_start: 56000
        myst_docker_udp_end: 56100
        services: []
"""


@pytest.fixture()
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "devices.yaml"
    path.write_text(_CONFIG_YAML, encoding="utf-8")
    monkeypatch.setattr(get_settings(), "devices_config_path", str(path))
    return path


def _device(device_id: str) -> Device:
    return Device(
        id=device_id,
        name=device_id,
        hostname=device_id,
        ip_vpn="100.64.0.1",
        luogo_id="casa_test",
        ssh_username="pi",
        ssh_port=22,
        ssh_key_path="/tmp/key",
    )


def test_myst_resolve_native_by_default(config_file) -> None:
    key = command_service._resolve_myst_command_key("myst_start", _device("rpi-nativo"))
    assert key == "myst_start_native"


def test_myst_resolve_docker_when_flagged(config_file) -> None:
    key = command_service._resolve_myst_command_key("myst_stop", _device("rpi-docker"))
    assert key == "myst_stop_docker"


def test_myst_resolve_unknown_device_defaults_native(config_file) -> None:
    # Device non presente in config (es. rimosso): fallback sicuro a nativo,
    # mai al comando docker (evita di eseguire 'docker ...' su chi non lo ha).
    key = command_service._resolve_myst_command_key("myst_restart", _device("rpi-sconosciuto"))
    assert key == "myst_restart_native"


def test_myst_resolve_leaves_other_keys_untouched(config_file) -> None:
    assert command_service._resolve_myst_command_key("reboot", _device("rpi-docker")) == "reboot"
    assert command_service._resolve_myst_command_key("myst_backup", _device("rpi-docker")) == "myst_backup"


def test_build_command_myst_native_vs_docker(config_file) -> None:
    native = command_service._build_command("myst_start", _device("rpi-nativo"), None)
    docker = command_service._build_command("myst_start", _device("rpi-docker"), None)
    assert "systemctl start mysterium-node" in native
    assert "docker start myst" in docker


def test_build_command_myst_docker_recreate_uses_udp_range(config_file) -> None:
    cmd = command_service._build_command(
        "myst_docker_recreate", _device("rpi-docker"), None,
        udp_start=56000, udp_end=56100,
    )
    assert "-p 56000-56100:56000-56100/udp" in cmd
    assert "--udp.ports=56000:56100" in cmd


def test_build_command_myst_docker_recreate_rejects_invalid_range(config_file) -> None:
    with pytest.raises(command_service.CommandError):
        command_service._build_command(
            "myst_docker_recreate", _device("rpi-docker"), None,
            udp_start=56100, udp_end=56000,  # start > end
        )
    with pytest.raises(command_service.CommandError):
        command_service._build_command(
            "myst_docker_recreate", _device("rpi-docker"), None,
            udp_start=None, udp_end=56100,
        )
    with pytest.raises(command_service.CommandError):
        command_service._build_command(
            "myst_docker_recreate", _device("rpi-docker"), None,
            udp_start=0, udp_end=70000,  # fuori range 1..65535
        )


def test_myst_service_is_docker(config_file) -> None:
    from app.services import myst_service

    assert myst_service.is_docker("rpi-docker") is True
    assert myst_service.is_docker("rpi-nativo") is False
    assert myst_service.is_docker("rpi-sconosciuto") is False


def test_myst_service_update_docker_node_rejects_native_device(config_file) -> None:
    from app.services import myst_service
    from app.services.myst_service import MystError

    with pytest.raises(MystError):
        myst_service.update_docker_node(db=None, device=_device("rpi-nativo"))


def test_restore_aborts_when_node_does_not_stop(monkeypatch) -> None:
    """Estrarre sopra un nodo ancora attivo puo' corrompere i suoi database."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(myst_service.TARGZ_ENTRY, b"dati")

    commands: list[str] = []

    def run_command(db, device, key, requested_by=None):
        commands.append(key)
        return CommandResult(device_id=device.id, command=key, status="error", detail="occupato")

    monkeypatch.setattr(command_service, "run_command", run_command)
    with pytest.raises(myst_service.MystError, match="non si è fermato: occupato"):
        myst_service.restore_backup(None, _device("rpi-nativo"), buf.getvalue())
    assert commands == ["myst_stop"]
