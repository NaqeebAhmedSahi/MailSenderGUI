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
APP_KIND = "email"
ALLOWED_PROVIDERS = ("gmail", "google_workspace", "outlook", "yahoo")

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
    "plesk": {
        "label": "Plesk panel",
        "host": "",
        "port": 587,
        "encryption": "starttls",
        "password_label": "Mailbox Password",
        "username_hint": "Full hosted email, for example info@yourdomain.com",
        "help": (
            "In Plesk open Mail → the mailbox → Mail Client Setup. "
            "Copy the outgoing SMTP server, port, username, and mailbox password."
        ),
        "host_from_domain": True,
        "strip_password_spaces": False,
    },
    "directadmin": {
        "label": "DirectAdmin panel",
        "host": "",
        "port": 465,
        "encryption": "ssl",
        "password_label": "Mailbox Password",
        "username_hint": "Full hosted email, for example info@yourdomain.com",
        "help": (
            "In DirectAdmin open E-mail Accounts, then the mailbox client settings. "
            "Outgoing server is usually mail.yourdomain.com."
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

# Step-by-step help shown in the mailbox guide modal.
PROVIDER_GUIDES: dict[str, dict] = {
    "gmail": {
        "title": "Gmail — where to get each setting",
        "intro": (
            "Gmail does not use the normal login password for this app. "
            "Create a Google App Password, then copy the values below into MailFlow Pro."
        ),
        "fields": [
            ("Sender Email", "Your full Gmail address, for example you@gmail.com", "The Gmail inbox you will send from"),
            ("From Name", "The name recipients see, for example Ali Khan", "You choose this. It is not taken from Google."),
            ("SMTP Username", "The same full Gmail address", "Same as Sender Email"),
            ("App Password", "16-letter Google App Password, not the normal Gmail password", "Google Account → Security → App passwords"),
            ("SMTP Host", "smtp.gmail.com", "Filled automatically when you select Gmail"),
            ("SMTP Port", "587", "Filled automatically"),
            ("Encryption", "STARTTLS (587)", "Filled automatically"),
        ],
        "steps": [
            "Open https://myaccount.google.com and sign in to the Gmail account.",
            "Open Security.",
            "Turn on 2-Step Verification if it is off. App passwords need this.",
            "Open App passwords. You can also search Google Account for “App passwords”.",
            "Create an app password named MailFlow Pro.",
            "Copy the 16-letter password Google shows. Spaces are fine.",
            "In MailFlow Pro select Mailbox type = Gmail.",
            "Paste Sender Email, SMTP Username, and the App Password.",
            "Leave SMTP Host = smtp.gmail.com, Port = 587, Encryption = STARTTLS.",
            "Click Test Connection. If it succeeds, load the Excel list and send.",
        ],
    },
    "google_workspace": {
        "title": "Google Workspace — where to get each setting",
        "intro": (
            "This is a company domain hosted on Google, for example you@yourdomain.com. "
            "SMTP is the same as Gmail. Use a Google App Password for that mailbox."
        ),
        "fields": [
            ("Sender Email", "Full Workspace email, for example sales@yourdomain.com", "Google Workspace mailbox"),
            ("From Name", "Company or person name recipients should see", "You choose this"),
            ("SMTP Username", "The same full Workspace email", "Same as Sender Email"),
            ("App Password", "Google App Password for that Workspace user", "Google Account → Security → App passwords"),
            ("SMTP Host", "smtp.gmail.com", "Filled automatically"),
            ("SMTP Port", "587", "Filled automatically"),
            ("Encryption", "STARTTLS (587)", "Filled automatically"),
        ],
        "steps": [
            "Sign in to the Workspace mailbox at https://myaccount.google.com.",
            "Open Security and turn on 2-Step Verification if needed.",
            "Create an App password for MailFlow Pro and copy it.",
            "If App passwords is missing, ask the Workspace admin to allow App passwords / less secure app access policy for SMTP.",
            "In MailFlow Pro select Google Workspace (domain on Google).",
            "Enter the full domain email, From Name, SMTP Username, and App Password.",
            "Keep Host smtp.gmail.com, Port 587, STARTTLS.",
            "Click Test Connection, then send the campaign.",
        ],
    },
    "outlook": {
        "title": "Outlook / Microsoft 365 — where to get each setting",
        "intro": "Use the Outlook or Microsoft 365 mailbox login. If normal password fails, create a Microsoft app password.",
        "fields": [
            ("Sender Email", "Full Outlook or Microsoft 365 email", "The mailbox you send from"),
            ("From Name", "Name recipients should see", "You choose this"),
            ("SMTP Username", "The same full email", "Same as Sender Email"),
            ("Password", "Mailbox password or Microsoft app password", "Microsoft account → Security"),
            ("SMTP Host", "smtp.office365.com", "Filled automatically"),
            ("SMTP Port", "587", "Filled automatically"),
            ("Encryption", "STARTTLS (587)", "Filled automatically"),
        ],
        "steps": [
            "Confirm the mailbox can sign in at https://outlook.live.com or https://outlook.office.com.",
            "In MailFlow Pro select Outlook / Microsoft 365.",
            "Enter Sender Email, From Name, and SMTP Username as the full email.",
            "Enter the mailbox password. If login fails, create an app password in the Microsoft account security page.",
            "Keep Host smtp.office365.com, Port 587, STARTTLS.",
            "Click Test Connection, then send.",
        ],
    },
    "yahoo": {
        "title": "Yahoo Mail — where to get each setting",
        "intro": "Yahoo needs an app password from Yahoo Account Security.",
        "fields": [
            ("Sender Email", "Full Yahoo address", "The Yahoo mailbox"),
            ("From Name", "Name recipients should see", "You choose this"),
            ("SMTP Username", "The same full Yahoo address", "Same as Sender Email"),
            ("App Password", "Yahoo app password", "Yahoo Account Security → Generate app password"),
            ("SMTP Host", "smtp.mail.yahoo.com", "Filled automatically"),
            ("SMTP Port", "587", "Filled automatically"),
            ("Encryption", "STARTTLS (587)", "Filled automatically"),
        ],
        "steps": [
            "Sign in to Yahoo and open Account Security.",
            "Generate an app password for MailFlow Pro.",
            "In MailFlow Pro select Yahoo Mail.",
            "Enter the Yahoo email, From Name, username, and app password.",
            "Keep Host smtp.mail.yahoo.com, Port 587, STARTTLS.",
            "Click Test Connection, then send.",
        ],
    },
    "hostinger": {
        "title": "Hostinger hPanel — where to get each setting",
        "intro": (
            "Use the domain mailbox created in Hostinger, for example info@yourdomain.com. "
            "The password is the mailbox password from hPanel, not the Hostinger account login."
        ),
        "fields": [
            ("Sender Email", "Full hosted email, for example info@yourdomain.com", "hPanel → Emails → the mailbox"),
            ("From Name", "Company or person name recipients should see", "You choose this"),
            ("SMTP Username", "The same full hosted email", "Same as Sender Email"),
            ("Mailbox Password", "Password of that email account", "hPanel → Emails → mailbox password"),
            ("SMTP Host", "smtp.hostinger.com", "hPanel mailbox configuration / Connect apps"),
            ("SMTP Port", "465, or 587 if 465 is blocked", "hPanel outgoing SMTP settings"),
            ("Encryption", "SSL for 465, STARTTLS for 587", "Match the port"),
        ],
        "steps": [
            "Log in to Hostinger hPanel.",
            "Open Emails and select the domain.",
            "Create the mailbox if it does not exist yet, and set its password.",
            "Open that mailbox, then Configuration / Connect Apps & Devices / Email client settings.",
            "Copy the outgoing server. It is usually smtp.hostinger.com.",
            "Copy the port: 465 with SSL, or 587 with STARTTLS.",
            "Username is the full email address.",
            "Password is the mailbox password, not the hPanel login password.",
            "In MailFlow Pro select Hostinger (hPanel).",
            "Paste Sender Email, From Name, SMTP Username, password, host, and port.",
            "Click Test Connection. If 465 fails, try Port 587 and STARTTLS.",
        ],
    },
    "cpanel": {
        "title": "cPanel — where to get each setting",
        "intro": (
            "Use the email account created in cPanel. "
            "The password is the mailbox password, not the cPanel login password."
        ),
        "fields": [
            ("Sender Email", "Full hosted email, for example info@yourdomain.com", "cPanel → Email Accounts"),
            ("From Name", "Company or person name recipients should see", "You choose this"),
            ("SMTP Username", "The same full hosted email", "cPanel mail client settings"),
            ("Mailbox Password", "Password of that email account", "cPanel → Email Accounts → Manage / Password"),
            ("SMTP Host", "Usually mail.yourdomain.com", "cPanel → Connect Devices / Configure Mail Client → Outgoing Server"),
            ("SMTP Port", "465 SSL, or 587 STARTTLS", "Same mail client settings page"),
            ("Encryption", "SSL for 465, STARTTLS for 587", "Match the port shown in cPanel"),
        ],
        "steps": [
            "Log in to cPanel for the domain.",
            "Open Email → Email Accounts.",
            "Create the mailbox if needed, or click Manage / Check Email on the existing one.",
            "Open Connect Devices or Configure Mail Client.",
            "Find Manual Settings. Copy Outgoing Server, usually mail.yourdomain.com.",
            "Copy SMTP Port: 465 with SSL, or 587 with TLS/STARTTLS.",
            "Username is the full email address.",
            "Password is the email account password. Reset it in Email Accounts if you do not know it.",
            "In MailFlow Pro select cPanel / domain hosting.",
            "Enter the sender email. The host fills as mail.yourdomain.com. Change it if cPanel shows a different outgoing server.",
            "Enter SMTP Username, mailbox password, port, and encryption.",
            "Click Test Connection, then send the campaign.",
        ],
    },
    "plesk": {
        "title": "Plesk — where to get each setting",
        "intro": "Use the mailbox from Plesk Mail. Copy the mail client setup values into this app.",
        "fields": [
            ("Sender Email", "Full hosted email", "Plesk → Mail"),
            ("From Name", "Name recipients should see", "You choose this"),
            ("SMTP Username", "The same full email", "Plesk mail client setup"),
            ("Mailbox Password", "Password of that email account", "Plesk → Mail → the mailbox"),
            ("SMTP Host", "Usually mail.yourdomain.com", "Plesk → Mail Client Setup → Outgoing mail server"),
            ("SMTP Port", "587 STARTTLS, or 465 SSL", "Same setup page"),
            ("Encryption", "STARTTLS or SSL", "Match the port"),
        ],
        "steps": [
            "Log in to Plesk.",
            "Open Mail and select the domain mailbox.",
            "Open Mail Client Setup or the email client configuration page.",
            "Copy outgoing SMTP server, port, username, and encryption.",
            "Use the mailbox password, not the Plesk login password.",
            "In MailFlow Pro select Plesk panel and paste those values.",
            "Click Test Connection, then send.",
        ],
    },
    "directadmin": {
        "title": "DirectAdmin — where to get each setting",
        "intro": "Use the DirectAdmin email account and its mailbox password.",
        "fields": [
            ("Sender Email", "Full hosted email", "DirectAdmin → E-mail Accounts"),
            ("From Name", "Name recipients should see", "You choose this"),
            ("SMTP Username", "The same full email", "Same as Sender Email"),
            ("Mailbox Password", "Password of that email account", "DirectAdmin email account password"),
            ("SMTP Host", "Usually mail.yourdomain.com", "DirectAdmin mail client settings"),
            ("SMTP Port", "465 SSL, or 587 STARTTLS", "Mail client settings"),
            ("Encryption", "SSL or STARTTLS", "Match the port"),
        ],
        "steps": [
            "Log in to DirectAdmin.",
            "Open E-mail Manager → E-mail Accounts.",
            "Create or open the mailbox and note the password.",
            "Open the mail client / configuration details if DirectAdmin shows them.",
            "Outgoing server is usually mail.yourdomain.com.",
            "In MailFlow Pro select DirectAdmin panel and paste email, username, password, host, and port.",
            "Click Test Connection, then send.",
        ],
    },
    "custom": {
        "title": "Any other hosting panel — where to get each setting",
        "intro": (
            "Every panel has an email client or SMTP page. "
            "Copy the outgoing values from that page. Do not guess if the panel shows different values."
        ),
        "fields": [
            ("Sender Email", "Full hosted email", "The mailbox created in the hosting panel"),
            ("From Name", "Name recipients should see", "You choose this"),
            ("SMTP Username", "Usually the full email", "Panel SMTP / mail client page"),
            ("Mailbox Password", "Password of that email account", "Panel email account password"),
            ("SMTP Host", "Outgoing server from the panel", "Look for SMTP, Outgoing server, or Mail client settings"),
            ("SMTP Port", "465 or 587 in most panels", "Same SMTP page"),
            ("Encryption", "SSL on 465, STARTTLS on 587", "Match the port"),
        ],
        "steps": [
            "Log in to the hosting panel: hPanel, cPanel, Plesk, DirectAdmin, GoDaddy, Namecheap, or the host’s own panel.",
            "Open Email, Email Accounts, or Mail.",
            "Open the mailbox, then Connect Devices, Configure Mail Client, or SMTP settings.",
            "Copy Outgoing / SMTP server, port, encryption, and username.",
            "Username is almost always the full email address.",
            "Password is the mailbox password.",
            "In MailFlow Pro select Any other hosting / custom SMTP.",
            "Paste every value exactly as the panel shows it.",
            "Click Test Connection. If SSL fails, try the other common pair: 587 + STARTTLS, or 465 + SSL.",
        ],
    },
}

PROVIDER_LABELS = [PROVIDERS[key]["label"] for key in ALLOWED_PROVIDERS if key in PROVIDERS]
LABEL_TO_PROVIDER = {PROVIDERS[key]["label"]: key for key in ALLOWED_PROVIDERS if key in PROVIDERS}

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


def provider_guide(key: str) -> dict:
    return PROVIDER_GUIDES.get(key, PROVIDER_GUIDES[DEFAULT_PROVIDER])


def format_provider_guide(key: str) -> str:
    guide = provider_guide(key)
    lines = [guide["title"], "", guide["intro"], "", "What to enter in MailFlow Pro", ""]
    for field, value, source in guide["fields"]:
        lines.append(f"{field}")
        lines.append(f"  Enter: {value}")
        lines.append(f"  Where to get it: {source}")
        lines.append("")
    lines.append("Steps")
    lines.append("")
    for index, step in enumerate(guide["steps"], start=1):
        lines.append(f"{index}. {step}")
    return "\n".join(lines)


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
