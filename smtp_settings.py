"""SMTP provider presets and connection helpers for Gmail and hosted mail."""

from __future__ import annotations

import smtplib
import ssl
from contextlib import contextmanager
from email.utils import parseaddr
from typing import Iterator

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587
DEFAULT_ENCRYPTION = "starttls"
DEFAULT_PROVIDER = "gmail"

ENCRYPTION_CHOICES = ("auto", "ssl", "starttls", "none")

# Hosted mailboxes almost always log in with the full email address.
PROVIDERS: dict[str, dict] = {
    "gmail": {
        "label": "Gmail",
        "host": "smtp.gmail.com",
        "port": 587,
        "encryption": "starttls",
        "password_label": "App Password",
        "username_hint": "Usually the same as the sender email",
        "help": (
            "Gmail needs an App Password, not the normal login password. "
            "Turn on 2-Step Verification, then create an App Password in the Google account."
        ),
        "strip_password_spaces": True,
    },
    "google_workspace": {
        "label": "Google Workspace (domain on Google)",
        "host": "smtp.gmail.com",
        "port": 587,
        "encryption": "starttls",
        "password_label": "App Password",
        "username_hint": "Full Workspace email, for example you@yourdomain.com",
        "help": (
            "Use the Workspace mailbox and a Google App Password. "
            "SMTP is the same as Gmail: smtp.gmail.com on port 587."
        ),
        "strip_password_spaces": True,
    },
    "outlook": {
        "label": "Outlook / Microsoft 365",
        "host": "smtp.office365.com",
        "port": 587,
        "encryption": "starttls",
        "password_label": "Password or App Password",
        "username_hint": "Full Outlook or Microsoft 365 email",
        "help": (
            "Outlook.com and Microsoft 365 use smtp.office365.com on port 587 with STARTTLS. "
            "If login fails, create an app password in the Microsoft account."
        ),
        "strip_password_spaces": False,
    },
    "yahoo": {
        "label": "Yahoo Mail",
        "host": "smtp.mail.yahoo.com",
        "port": 587,
        "encryption": "starttls",
        "password_label": "App Password",
        "username_hint": "Full Yahoo email",
        "help": "Yahoo needs an app password from Yahoo Account Security.",
        "strip_password_spaces": True,
    },
    "hostinger": {
        "label": "Hostinger (hPanel)",
        "host": "smtp.hostinger.com",
        "port": 465,
        "encryption": "ssl",
        "password_label": "Mailbox Password",
        "username_hint": "Full hosted email, for example info@yourdomain.com",
        "help": (
            "In Hostinger hPanel open Emails → the mailbox → Configuration. "
            "Use smtp.hostinger.com, port 465 SSL (or 587 STARTTLS), "
            "username = full email, password = the mailbox password."
        ),
        "strip_password_spaces": False,
    },
    "cpanel": {
        "label": "cPanel / domain hosting",
        "host": "",
        "port": 465,
        "encryption": "ssl",
        "password_label": "Mailbox Password",
        "username_hint": "Full hosted email, for example info@yourdomain.com",
        "help": (
            "In cPanel open Email Accounts → Connect Devices / Configure Mail Client. "
            "Outgoing server is usually mail.yourdomain.com, port 465 SSL or 587 STARTTLS. "
            "Username is the full email. Password is the mailbox password."
        ),
        "host_from_domain": True,
        "strip_password_spaces": False,
    },
    "custom": {
        "label": "Any other hosting / custom SMTP",
        "host": "",
        "port": 587,
        "encryption": "starttls",
        "password_label": "Mailbox Password",
        "username_hint": "Usually the full email address",
        "help": (
            "Open your hosting panel email settings (hPanel, cPanel, Plesk, DirectAdmin, "
            "or any other panel) and copy the outgoing SMTP host, port, encryption, "
            "username, and mailbox password."
        ),
        "strip_password_spaces": False,
    },
}

PROVIDER_LABELS = [item["label"] for item in PROVIDERS.values()]
LABEL_TO_PROVIDER = {item["label"]: key for key, item in PROVIDERS.items()}

DOMAIN_PROVIDER_HINTS = {
    "gmail.com": "gmail",
    "googlemail.com": "gmail",
    "outlook.com": "outlook",
    "hotmail.com": "outlook",
    "live.com": "outlook",
    "msn.com": "outlook",
    "office365.com": "outlook",
    "yahoo.com": "yahoo",
    "ymail.com": "yahoo",
}


def provider_choices() -> list[str]:
    return list(PROVIDER_LABELS)


def provider_key_from_label(label: str) -> str:
    return LABEL_TO_PROVIDER.get(label, DEFAULT_PROVIDER)


def provider_label(key: str) -> str:
    return PROVIDERS.get(key, PROVIDERS[DEFAULT_PROVIDER])["label"]


def get_provider(key: str) -> dict:
    return PROVIDERS.get(key, PROVIDERS[DEFAULT_PROVIDER])


def email_domain(address: str) -> str:
    parsed = parseaddr(address or "")[1] or (address or "")
    if "@" not in parsed:
        return ""
    return parsed.rsplit("@", 1)[-1].strip().lower()


def guess_provider_from_email(address: str) -> str | None:
    domain = email_domain(address)
    if not domain:
        return None
    if domain in DOMAIN_PROVIDER_HINTS:
        return DOMAIN_PROVIDER_HINTS[domain]
    return None


def mail_host_for_domain(address: str) -> str:
    domain = email_domain(address)
    if not domain:
        return ""
    return f"mail.{domain}"


def resolve_encryption(port: int, encryption: str | None) -> str:
    value = (encryption or "auto").strip().lower()
    if value in {"ssl", "smtps", "tls-ssl"}:
        return "ssl"
    if value in {"starttls", "tls"}:
        return "starttls"
    if value in {"none", "plain", "off"}:
        return "none"
    # auto
    if int(port) == 465:
        return "ssl"
    if int(port) in {587, 25, 2525}:
        return "starttls"
    return "starttls"


def normalize_password(password: str, provider: str = "") -> str:
    cleaned = (password or "").replace("\r", "").replace("\n", "").strip()
    if get_provider(provider).get("strip_password_spaces"):
        cleaned = cleaned.replace(" ", "")
    return cleaned


def apply_provider_defaults(
    provider: str,
    sender: str = "",
    *,
    keep_custom_host: str = "",
) -> dict:
    preset = get_provider(provider)
    host = preset.get("host") or ""
    if preset.get("host_from_domain"):
        host = mail_host_for_domain(sender) or keep_custom_host or host
    elif not host:
        host = keep_custom_host
    return {
        "provider": provider if provider in PROVIDERS else DEFAULT_PROVIDER,
        "smtp_host": host,
        "smtp_port": int(preset.get("port") or DEFAULT_SMTP_PORT),
        "encryption": preset.get("encryption") or DEFAULT_ENCRYPTION,
        "password_label": preset.get("password_label") or "Password",
        "help": preset.get("help") or "",
        "username_hint": preset.get("username_hint") or "",
    }


def smtp_login_username(sender: str, username: str | None = None) -> str:
    value = (username or "").strip()
    if value:
        return value
    return (parseaddr(sender or "")[1] or sender or "").strip()


def envelope_sender(sender: str) -> str:
    return (parseaddr(sender or "")[1] or sender or "").strip()


def _ssl_context(verify_ssl: bool) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if not verify_ssl:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


@contextmanager
def smtp_connection(
    host: str,
    port: int,
    encryption: str = "auto",
    *,
    timeout: int = 30,
    verify_ssl: bool = True,
) -> Iterator[smtplib.SMTP]:
    """Open an SMTP session using SSL, STARTTLS, or plain SMTP."""
    mode = resolve_encryption(int(port), encryption)
    context = _ssl_context(verify_ssl)
    server: smtplib.SMTP
    if mode == "ssl":
        server = smtplib.SMTP_SSL(host, int(port), timeout=timeout, context=context)
    else:
        server = smtplib.SMTP(host, int(port), timeout=timeout)
    try:
        server.ehlo()
        if mode == "starttls":
            server.starttls(context=context)
            server.ehlo()
        yield server
    finally:
        try:
            server.quit()
        except Exception:
            try:
                server.close()
            except Exception:
                pass


def test_smtp_login(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    encryption: str = "auto",
    verify_ssl: bool = True,
    timeout: int = 30,
) -> str:
    """Connect and log in. Returns a short success message or raises."""
    if not host:
        raise ValueError("SMTP host is required.")
    if not username:
        raise ValueError("SMTP username is required.")
    if not password:
        raise ValueError("Mailbox password is required.")

    mode = resolve_encryption(int(port), encryption)
    with smtp_connection(
        host,
        int(port),
        mode,
        timeout=timeout,
        verify_ssl=verify_ssl,
    ) as server:
        server.login(username, password)
    return f"Connected to {host}:{port} with {mode.upper()} and logged in as {username}."
