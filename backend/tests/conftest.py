"""Segreti di test: l'app rifiuta l'avvio con i default CHANGE_ME."""
import os

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-0123456789abcdef")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
