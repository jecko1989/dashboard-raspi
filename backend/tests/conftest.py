"""Ambiente di test: segreti fittizi e nessun contatto con DB e device reali."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-0123456789abcdef")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")

# Forzati (non setdefault): hanno la precedenza sul .env di chi lancia i test, che
# punta al DB di sviluppo e ai Raspberry veri.
_tmp = Path(tempfile.mkdtemp(prefix="dashboard-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["DEVICES_CONFIG_PATH"] = str(_tmp / "devices.yaml")
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["SETTINGS_ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="  # fittizia
