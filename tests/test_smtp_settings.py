"""Tests for hosted SMTP presets and connection handling."""

from __future__ import annotations

import smtplib
import unittest
from unittest.mock import MagicMock, patch

from mail_core import _wait_between_emails, create_message, send_email
from smtp_settings import (
    ALLOWED_PROVIDERS,
    PROVIDERS,
    apply_provider_defaults,
    provider_choices,
    format_provider_guide,
    guess_provider_from_email,
    mail_host_for_domain,
    normalize_password,
    provider_guide,
    resolve_encryption,
    smtp_connection,
    test_smtp_login,
)


class ProviderPresetTests(unittest.TestCase):
    def test_gmail_defaults(self):
        defaults = apply_provider_defaults("gmail", "you@gmail.com")
        self.assertEqual(defaults["smtp_host"], "smtp.gmail.com")
        self.assertEqual(defaults["smtp_port"], 587)
        self.assertEqual(defaults["encryption"], "starttls")

    def test_hostinger_defaults(self):
        defaults = apply_provider_defaults("hostinger", "info@example.com")
        self.assertEqual(defaults["smtp_host"], "smtp.hostinger.com")
        self.assertEqual(defaults["smtp_port"], 465)
        self.assertEqual(defaults["encryption"], "ssl")

    def test_cpanel_fills_mail_host_from_domain(self):
        defaults = apply_provider_defaults("cpanel", "sales@acme-example.com")
        self.assertEqual(defaults["smtp_host"], "mail.acme-example.com")
        self.assertEqual(defaults["smtp_port"], 465)
        self.assertEqual(mail_host_for_domain("sales@acme-example.com"), "mail.acme-example.com")

    def test_guess_provider_from_email(self):
        self.assertEqual(guess_provider_from_email("a@gmail.com"), "gmail")
        self.assertEqual(guess_provider_from_email("a@outlook.com"), "outlook")
        self.assertIsNone(guess_provider_from_email("info@company.com"))

    def test_encryption_auto(self):
        self.assertEqual(resolve_encryption(465, "auto"), "ssl")
        self.assertEqual(resolve_encryption(587, "auto"), "starttls")
        self.assertEqual(resolve_encryption(465, "starttls"), "starttls")

    def test_gmail_password_strips_spaces_and_newlines(self):
        self.assertEqual(normalize_password("abcd efgh ijkl mnop\n", "gmail"), "abcdefghijklmnop")
        self.assertEqual(normalize_password(" mailbox-secret \n", "cpanel"), "mailbox-secret")

    def test_email_app_hides_domain_panels(self):
        labels = provider_choices()
        self.assertIn("Gmail", labels)
        self.assertNotIn("Hostinger (hPanel)", labels)
        self.assertNotIn("cPanel / domain hosting", labels)
        self.assertEqual(tuple(ALLOWED_PROVIDERS), ("gmail", "google_workspace", "outlook", "yahoo"))

    def test_every_provider_has_setup_guide(self):
        for key in PROVIDERS:
            guide = provider_guide(key)
            text = format_provider_guide(key)
            self.assertTrue(guide["steps"])
            self.assertIn("SMTP Host", text)
            self.assertIn("SMTP Username", text)
            self.assertIn("Where to get it:", text)


class WaitIntervalTests(unittest.TestCase):
    def test_wait_stops_early(self):
        stopped = {"value": False}

        def should_stop():
            return stopped["value"]

        stopped["value"] = True
        _wait_between_emails(5, should_stop)


class MessageHeaderTests(unittest.TestCase):
    def test_from_name_and_reply_to(self):
        message = create_message(
            "info@company.com",
            "lead@example.com",
            "Hello",
            "Body",
            from_name="Company Sales",
            reply_to="sales@company.com",
        )
        self.assertIn("Company Sales", message["From"])
        self.assertIn("info@company.com", message["From"])
        self.assertEqual(message["Reply-To"], "sales@company.com")


class SmtpConnectionTests(unittest.TestCase):
    def test_ssl_uses_smtp_ssl(self):
        fake = MagicMock()
        with patch("smtp_settings.smtplib.SMTP_SSL", return_value=fake) as ssl_ctor:
            with smtp_connection("smtp.hostinger.com", 465, "ssl"):
                pass
        ssl_ctor.assert_called_once()
        fake.login.assert_not_called()
        fake.quit.assert_called()

    def test_starttls_uses_smtp_and_starttls(self):
        fake = MagicMock()
        with patch("smtp_settings.smtplib.SMTP", return_value=fake) as smtp_ctor:
            with smtp_connection("smtp.gmail.com", 587, "starttls"):
                pass
        smtp_ctor.assert_called_once()
        fake.starttls.assert_called()
        fake.quit.assert_called()

    def test_send_email_logs_in_with_username(self):
        fake = MagicMock()
        with patch("mail_core.smtp_connection") as connection:
            connection.return_value.__enter__.return_value = fake
            connection.return_value.__exit__.return_value = False
            send_email(
                "mail.company.com",
                465,
                "info@company.com",
                "secret",
                "lead@example.com",
                "Hello",
                "Body",
                smtp_username="info@company.com",
                encryption="ssl",
                provider="cpanel",
            )
        fake.login.assert_called_once_with("info@company.com", "secret")
        fake.sendmail.assert_called_once()

    def test_connection_login(self):
        fake = MagicMock()
        with patch("smtp_settings.smtp_connection") as connection:
            connection.return_value.__enter__.return_value = fake
            connection.return_value.__exit__.return_value = False
            message = test_smtp_login(
                host="smtp.hostinger.com",
                port=465,
                username="info@company.com",
                password="secret",
                encryption="ssl",
            )
        fake.login.assert_called_once_with("info@company.com", "secret")
        self.assertIn("smtp.hostinger.com:465", message)

    def test_auth_error_bubbles_up(self):
        fake = MagicMock()
        fake.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad login")
        with patch("mail_core.smtp_connection") as connection:
            connection.return_value.__enter__.return_value = fake
            connection.return_value.__exit__.return_value = False
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                send_email(
                    "smtp.gmail.com",
                    587,
                    "you@gmail.com",
                    "bad",
                    "lead@example.com",
                    "Hello",
                    "Body",
                )


if __name__ == "__main__":
    unittest.main()
