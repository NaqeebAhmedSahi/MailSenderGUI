#!/usr/bin/env python3
"""Premium GUI for Excel bulk mail sending."""

from __future__ import annotations

import re
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover
    Image = ImageTk = None

from html_editor import HtmlEditor, SignatureEditor, html_to_plain
import shutil

from session_store import SessionStore, get_data_dir
from mail_core import (
    DEFAULT_SMTP_HOST,
    DEFAULT_SMTP_PORT,
    IMAGE_EXTENSIONS,
    SIGNATURE_IMAGE_CID,
    SIGNATURE_TEXT_EXTENSIONS,
    append_signature,
    strip_signature_marker,
    collect_recipients,
    is_valid_email,
    list_columns,
    load_workbook,
    send_bulk_emails,
)
from smtp_settings import (
    ALLOWED_PROVIDERS,
    DEFAULT_PROVIDER,
    apply_provider_defaults,
    get_provider,
    guess_provider_from_email,
    normalize_password,
    provider_choices,
    provider_key_from_label,
    format_provider_guide,
    provider_guide,
    provider_label,
    smtp_login_username,
    test_smtp_login,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Signature = the company logo only. The closing text lives in the email body.
DEFAULT_SIGNATURE_HTML = "<div>{{LOGO}}</div>"

# Closing text for the email body; {{SIGNATURE}} is where the logo goes
# (matches templates/email_body_template.html).
DEFAULT_BODY_CLOSING_HTML = (
    '<div style="color:#1f4e79;">With kind regards,<br>'
    "International Sales Manager Pakistan<br>"
    "<strong>Areesha Hassan</strong></div>"
    "<div>{{SIGNATURE}}</div>"
    '<div style="color:#1f4e79;">'
    'Mobile/WhatsApp: <a href="tel:+923083731070" style="color:#1155cc;">+92 308 3731070</a><br>'
    'UK Contact: <a href="tel:+447791126222" style="color:#1155cc;">+44 7791 126222</a><br>'
    '<a href="https://www.surgicalsense.co.uk" style="color:#1155cc;">www.surgicalsense.co.uk</a>'
    "</div>"
)
DEFAULT_BODY_HTML = "<div>Dear Sir/Madam,<br><br><br></div>" + DEFAULT_BODY_CLOSING_HTML
# Earlier versions kept this text inside the signature; such saved
# signatures are moved into the body on load.
_CLOSING_KEY_TEXT = "International Sales Manager Pakistan"
# Bump when the company template changes: older saved setups are upgraded.
TEMPLATE_VERSION = 2
DEFAULT_LOGO_KEY = "default"
# Display size of the signature logo (matches the company signature layout).
LOGO_MAX_WIDTH = 125
LOGO_MAX_HEIGHT = 40


def trimmed_logo(path: str) -> str:
    """Return a copy of the logo with empty white/transparent borders removed.

    The copy lives in the data folder; the original path is returned when
    nothing needs trimming or the image can't be read.
    """
    if not path or Image is None or Path(path).name == "default_logo.png":
        return path  # the bundled logo is already trimmed
    try:
        from PIL import ImageChops

        with Image.open(path) as img:
            rgba = img.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        flat = Image.alpha_composite(white, rgba).convert("RGB")
        diff = ImageChops.difference(flat, Image.new("RGB", flat.size, (255, 255, 255)))
        box = diff.convert("L").point(lambda v: 255 if v > 25 else 0).getbbox()
        if not box:
            return path
        pad = 2
        left, top, right, bottom = box
        box = (max(0, left - pad), max(0, top - pad),
               min(flat.width, right + pad), min(flat.height, bottom + pad))
        if box == (0, 0, flat.width, flat.height):
            return path
        target = get_data_dir() / f"logo_{Path(path).stem}.png"
        rgba.crop(box).save(target)
        return str(target)
    except Exception:
        return path


def _resource_path(relative: str) -> Path:
    """Path to a bundled file, both from source and inside the PyInstaller exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def default_logo_path() -> str:
    """Copy the bundled logo to the user's data folder (stable path) and return it."""
    target = get_data_dir() / "default_logo.png"
    source = _resource_path("assets/default_logo.png")
    try:
        if source.exists() and (not target.exists() or target.stat().st_size != source.stat().st_size):
            shutil.copyfile(source, target)
    except OSError:
        return str(source) if source.exists() else ""
    return str(target) if target.exists() else ""

COLORS = {
    "bg": "#0B0F19",
    "surface": "#111827",
    "surface_alt": "#1A2234",
    "border": "#243047",
    "text": "#F8FAFC",
    "muted": "#94A3B8",
    "accent": "#6366F1",
    "accent_hover": "#818CF8",
    "success": "#22C55E",
    "warning": "#F59E0B",
    "danger": "#EF4444",
}
APP_TITLE = "MailFlow Email — Gmail, Outlook, Yahoo"
APP_BRAND = "MailFlow Email"
APP_TAGLINE = "Personal mailboxes only"
APP_BANNER = "This app sends from Gmail, Google Workspace, Outlook, and Yahoo. For Hostinger, cPanel, and other domain panels, open MailFlow Domain."

SCROLL_STEP = 3


def _resolve_widget(widget, root=None):
    if widget is None:
        return None
    if not isinstance(widget, str):
        return widget
    # Transient dialogs (file picker, color chooser, etc.) are not app children.
    if "__tk_" in widget or widget.endswith(".!dialog"):
        return None
    try:
        if root is not None:
            return root.winfo_toplevel().nametowidget(widget)
    except (tk.TclError, KeyError, AttributeError):
        pass
    try:
        if tk._default_root is not None:
            return tk._default_root.nametowidget(widget)
    except (tk.TclError, KeyError, AttributeError):
        return None
    return None


def _widget_contains(root_widget, event_widget) -> bool:
    event_widget = _resolve_widget(event_widget, root_widget)
    if event_widget is None:
        return False

    current = event_widget
    while current is not None:
        if current == root_widget:
            return True
        try:
            current = current.master
        except (tk.TclError, AttributeError):
            break
    return False


def _wheel_delta(event) -> int:
    if getattr(event, "num", None) == 4:
        return -1
    if getattr(event, "num", None) == 5:
        return 1
    if not getattr(event, "delta", 0):
        return 0
    if sys.platform.startswith("win"):
        return -int(event.delta / 120) if event.delta else 0
    if sys.platform == "darwin":
        return -event.delta
    return -int(event.delta)


def enable_textbox_scroll(textbox: ctk.CTkTextbox, step: int = SCROLL_STEP) -> None:
    inner = textbox._textbox

    def _scroll(direction: int, event) -> str:
        first, last = inner.yview()
        if direction < 0 and first <= 0.0:
            return ""
        if direction > 0 and last >= 1.0:
            return ""
        inner.yview_scroll(direction * step, "units")
        return "break"

    def on_wheel(event):
        direction = _wheel_delta(event)
        if direction:
            return _scroll(direction, event)
        return "break"

    targets = {textbox, inner, textbox._canvas}
    for widget in targets:
        widget.bind("<MouseWheel>", on_wheel, add="+")
        widget.bind("<Button-4>", lambda e: _scroll(-1, e), add="+")
        widget.bind("<Button-5>", lambda e: _scroll(1, e), add="+")


def enable_tktext_scroll(text_widget: tk.Text, step: int = SCROLL_STEP) -> None:
    def _scroll(direction: int, _event) -> str:
        first, last = text_widget.yview()
        if direction < 0 and first <= 0.0:
            return "break"
        if direction > 0 and last >= 1.0:
            return "break"
        text_widget.yview_scroll(direction * step, "units")
        return "break"

    def on_wheel(event):
        direction = _wheel_delta(event)
        if direction:
            return _scroll(direction, event)
        return "break"

    text_widget.bind("<MouseWheel>", on_wheel, add="+")
    text_widget.bind("<Button-4>", lambda e: _scroll(-1, e), add="+")
    text_widget.bind("<Button-5>", lambda e: _scroll(1, e), add="+")


def enable_scrollable_frame(
    frame: ctk.CTkScrollableFrame,
    textboxes: list[ctk.CTkTextbox] | None = None,
    step: int = SCROLL_STEP,
) -> None:
    canvas = frame._parent_canvas
    textboxes = textboxes or []

    def _textbox_can_scroll(event_widget, direction: int) -> ctk.CTkTextbox | None:
        for textbox in textboxes:
            if not _widget_contains(textbox, event_widget):
                continue
            inner = textbox._textbox
            first, last = inner.yview()
            if direction < 0 and first > 0.0:
                return textbox
            if direction > 0 and last < 1.0:
                return textbox
        return None

    def _scroll_frame(direction: int) -> None:
        if frame._orientation != "vertical":
            return
        first, last = canvas.yview()
        if direction < 0 and first <= 0.0:
            return
        if direction > 0 and last >= 1.0:
            return
        canvas.yview_scroll(direction * step, "units")

    def on_wheel(event):
        try:
            direction = _wheel_delta(event)
            if not direction:
                return "break"

            event_widget = _resolve_widget(getattr(event, "widget", None), frame)
            if event_widget is None:
                return "break"

            active_textbox = _textbox_can_scroll(event_widget, direction)
            if active_textbox is not None:
                active_textbox._textbox.yview_scroll(direction * step, "units")
                return "break"

            if frame.check_if_master_is_canvas(event_widget):
                _scroll_frame(direction)
        except Exception:
            pass
        return "break"

    frame.bind_all("<MouseWheel>", on_wheel, add="+")
    frame.bind_all("<Button-4>", on_wheel, add="+")
    frame.bind_all("<Button-5>", on_wheel, add="+")

    def cleanup() -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                frame.unbind_all(sequence)
            except tk.TclError:
                pass

    return cleanup


class EmailTagInput(ctk.CTkFrame):
    """Unlimited email chips: type an address and press Enter / Add."""

    def __init__(self, master, label: str, placeholder: str = "name@example.com", **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self._emails: list[str] = []
        self._chip_widgets: list[ctk.CTkFrame] = []

        ctk.CTkLabel(
            self,
            text=label,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        entry_row = ctk.CTkFrame(self, fg_color="transparent")
        entry_row.pack(fill="x")

        self.entry = ctk.CTkEntry(
            entry_row,
            placeholder_text=placeholder,
            height=38,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", self._on_enter)
        self.entry.bind("<KP_Enter>", self._on_enter)

        ctk.CTkButton(
            entry_row,
            text="Add",
            width=72,
            height=38,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            command=self._add_from_entry,
        ).pack(side="left")

        # Empty CTkFrames default to 200px tall, so the chip area is only
        # packed while it holds addresses (see _render_chips).
        self.chips = ctk.CTkFrame(self, fg_color="transparent", height=1)

        self.hint = ctk.CTkLabel(
            self,
            text="Press Enter to add. Unlimited addresses.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.hint.pack(fill="x", pady=(4, 10))

    def _on_enter(self, _event=None):
        self._add_from_entry()
        return "break"

    def _add_from_entry(self) -> None:
        raw = self.entry.get().strip()
        if not raw:
            return
        for part in re.split(r"[,;]", raw):
            email = part.strip()
            if email:
                self.add(email)
        self.entry.delete(0, "end")

    def add(self, email: str, *, silent: bool = False) -> bool:
        email = email.strip()
        if not email:
            return False
        if not is_valid_email(email):
            if not silent:
                messagebox.showwarning("Invalid Email", f"Not a valid email address:\n{email}")
            return False
        if email.lower() in {item.lower() for item in self._emails}:
            return False
        self._emails.append(email)
        self._render_chips()
        return True

    def remove(self, email: str) -> None:
        self._emails = [item for item in self._emails if item.lower() != email.lower()]
        self._render_chips()

    def get_emails(self) -> list[str]:
        return list(self._emails)

    def set_emails(self, emails: list[str]) -> None:
        self._emails = []
        for email in emails:
            if email and is_valid_email(str(email).strip()):
                normalized = str(email).strip()
                if normalized.lower() not in {item.lower() for item in self._emails}:
                    self._emails.append(normalized)
        self._render_chips()

    def clear(self) -> None:
        self._emails = []
        self._render_chips()

    def _render_chips(self) -> None:
        for widget in self._chip_widgets:
            widget.destroy()
        self._chip_widgets.clear()

        if not self._emails:
            self.chips.pack_forget()
            self.hint.configure(text="Press Enter to add. Unlimited addresses.")
            return

        self.chips.pack(fill="x", pady=(8, 0), before=self.hint)
        self.hint.configure(text=f"{len(self._emails)} address(es)")

        row = None
        for index, email in enumerate(self._emails):
            if index % 3 == 0:
                row = ctk.CTkFrame(self.chips, fg_color="transparent")
                row.pack(fill="x", pady=2)
                self._chip_widgets.append(row)

            chip = ctk.CTkFrame(
                row,
                fg_color=COLORS["surface_alt"],
                corner_radius=8,
                border_width=1,
                border_color=COLORS["border"],
            )
            chip.pack(side="left", padx=(0, 6), pady=2)

            ctk.CTkLabel(
                chip,
                text=email,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=COLORS["text"],
            ).pack(side="left", padx=(10, 4), pady=4)

            ctk.CTkButton(
                chip,
                text="×",
                width=24,
                height=24,
                corner_radius=6,
                fg_color="transparent",
                hover_color=COLORS["danger"],
                text_color=COLORS["muted"],
                font=ctk.CTkFont(size=14, weight="bold"),
                command=lambda e=email: self.remove(e),
            ).pack(side="left", padx=(0, 4), pady=2)


class Card(ctk.CTkFrame):
    def __init__(
        self,
        master,
        title: str,
        subtitle: str = "",
        on_save=None,
        **kwargs,
    ):
        super().__init__(
            master,
            fg_color=COLORS["surface"],
            corner_radius=16,
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 12))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text=title,
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        if on_save is not None:
            ctk.CTkButton(
                title_row,
                text="Save",
                width=88,
                height=32,
                corner_radius=8,
                fg_color=COLORS["accent"],
                hover_color=COLORS["accent_hover"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=on_save,
            ).pack(side="right")

        if subtitle:
            ctk.CTkLabel(
                header,
                text=subtitle,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=COLORS["muted"],
                anchor="w",
            ).pack(fill="x", pady=(4, 0))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=(0, 24))


class MailSenderApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(APP_TITLE)
        self.geometry("1120x780")
        self.minsize(980, 680)
        self.configure(fg_color=COLORS["bg"])

        self.recipients: list[str] = []
        self.skipped_invalid: list[str] = []
        self.sent_recipients: list[str] = []
        self.failed_recipients: list[str] = []
        self.attachment_paths: list[str] = []
        self.signature_image_path: str = ""
        self._sig_refresh_job = None
        self._recipient_stats = {"rows_scanned": 0, "raw_found": 0, "invalid": 0, "duplicates": 0}
        self._stop_requested = False
        self._sending = False
        self._closing = False
        self._testing_smtp = False
        self._loading_session = False
        self._guide_window = None
        self._scroll_cleanup = None
        self.session = SessionStore()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_layout()
        self.after(100, self._load_session)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_panel()

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(
            self,
            width=260,
            corner_radius=0,
            fg_color=COLORS["surface_alt"],
            border_width=0,
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=28, pady=(32, 28))

        ctk.CTkLabel(
            brand,
            text=APP_BRAND,
            font=ctk.CTkFont(family="Segoe UI", size=26, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            brand,
            text=APP_TAGLINE,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(6, 0))

        accent = ctk.CTkFrame(brand, height=3, fg_color=COLORS["accent"], corner_radius=2)
        accent.pack(fill="x", pady=(18, 0))

        steps = [
            ("1", "Connect your mailbox"),
            ("2", "Import recipients"),
            ("3", "Compose your message"),
            ("4", "Review and send"),
        ]
        for number, label in steps:
            row = ctk.CTkFrame(sidebar, fg_color="transparent")
            row.pack(fill="x", padx=28, pady=8)

            badge = ctk.CTkLabel(
                row,
                text=number,
                width=28,
                height=28,
                corner_radius=14,
                fg_color=COLORS["accent"],
                text_color=COLORS["text"],
                font=ctk.CTkFont(size=12, weight="bold"),
            )
            badge.pack(side="left")

            ctk.CTkLabel(
                row,
                text=label,
                font=ctk.CTkFont(family="Segoe UI", size=13),
                text_color=COLORS["muted"],
                anchor="w",
            ).pack(side="left", padx=(12, 0))

        footer = ctk.CTkFrame(sidebar, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=28, pady=28)

        ctk.CTkLabel(
            footer,
            text="Supports comma-separated\nemails in a single cell",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            justify="left",
            anchor="w",
        ).pack(fill="x")

    def _build_main_panel(self) -> None:
        self.main_scroll = ctk.CTkScrollableFrame(self, fg_color=COLORS["bg"], corner_radius=0)
        main = self.main_scroll
        main.grid(row=0, column=1, sticky="nsew", padx=(0, 8), pady=8)
        main.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(main, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=(24, 32), pady=(12, 20))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top,
            text="Email Campaign Setup",
            font=ctk.CTkFont(family="Segoe UI", size=30, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            top,
            text=APP_BANNER,
            font=ctk.CTkFont(family="Segoe UI", size=14),
            text_color=COLORS["muted"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(6, 0))

        self._build_account_card(main, row=1)
        self._build_recipients_card(main, row=2)
        self._build_compose_card(main, row=3)
        self._build_send_card(main, row=4)
        self._enable_scrolling()

    def _enable_scrolling(self) -> None:
        textboxes = [
            self.preview_box,
            self.log_box,
            self.body_editor.source_box,
        ]
        for textbox in textboxes:
            enable_textbox_scroll(textbox)
        enable_tktext_scroll(self.body_editor.visual_editor)
        enable_tktext_scroll(self.signature_editor.text)
        self._scroll_cleanup = enable_scrollable_frame(self.main_scroll, textboxes=textboxes)

    def _on_close(self) -> None:
        if self._closing:
            return

        if self._sending:
            if not messagebox.askyesno(
                "Exit",
                "Emails are still sending. Stop sending and close the app?",
            ):
                return
            self._stop_requested = True

        self._closing = True

        try:
            self._save_account(silent=True)
            self._save_message(silent=True)
            self._save_recipients(silent=True)
            self._persist_campaign()
        except Exception:
            pass

        if self._scroll_cleanup:
            try:
                self._scroll_cleanup()
            except Exception:
                pass
            self._scroll_cleanup = None

        try:
            self.quit()
        except Exception:
            pass

        try:
            self.destroy()
        except Exception:
            pass

    def _labeled_entry(
        self,
        parent,
        label: str,
        placeholder: str = "",
        show: str | None = None,
        default: str = "",
    ) -> ctk.CTkEntry:
        ctk.CTkLabel(
            parent,
            text=label,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        entry = ctk.CTkEntry(
            parent,
            placeholder_text=placeholder,
            height=42,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            show=show,
        )
        entry.pack(fill="x", pady=(0, 14))
        if default:
            entry.insert(0, default)
        return entry

    def _build_account_card(self, parent, row: int) -> None:
        card = Card(
            parent,
            title="Mailbox Connection",
            subtitle="Use Gmail, Google Workspace, Outlook, or Yahoo. Domain panels belong in MailFlow Domain.",
            on_save=self._save_account,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 16))
        card.grid_columnconfigure((0, 1), weight=1)

        provider_row = ctk.CTkFrame(card.body, fg_color="transparent")
        provider_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        provider_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            provider_row,
            text="Mailbox type",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

        self.provider_menu = ctk.CTkOptionMenu(
            provider_row,
            values=provider_choices(),
            height=42,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            dropdown_fg_color=COLORS["surface"],
            command=self._on_provider_changed,
        )
        self.provider_menu.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.provider_menu.set(provider_label(DEFAULT_PROVIDER))

        self.guide_button = ctk.CTkButton(
            provider_row,
            text="How to get these settings",
            height=42,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._show_provider_guide,
        )
        self.guide_button.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))

        self.provider_help = ctk.CTkLabel(
            card.body,
            text=get_provider(DEFAULT_PROVIDER)["help"] + " Click How to get these settings for the full steps.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
            justify="left",
            wraplength=820,
        )
        self.provider_help.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        left = ctk.CTkFrame(card.body, fg_color="transparent")
        left.grid(row=2, column=0, sticky="nsew", padx=(0, 12))
        right = ctk.CTkFrame(card.body, fg_color="transparent")
        right.grid(row=2, column=1, sticky="nsew", padx=(12, 0))

        self.sender_entry = self._labeled_entry(left, "Sender Email", "you@company.com")
        self.sender_entry.bind("<FocusOut>", self._on_sender_focus_out)
        self.from_name_entry = self._labeled_entry(left, "From Name (optional)", "Your Company")
        self.reply_to_entry = self._labeled_entry(left, "Reply-To (optional)", "sales@company.com")

        self.password_label = ctk.CTkLabel(
            left,
            text="App Password",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.password_label.pack(fill="x", pady=(0, 6))
        self.password_entry = ctk.CTkEntry(
            left,
            placeholder_text="••••••••••••••••",
            height=42,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            show="•",
        )
        self.password_entry.pack(fill="x", pady=(0, 14))

        self.smtp_username_entry = self._labeled_entry(
            right, "SMTP Username", "usually the full email address"
        )
        self.smtp_host_entry = self._labeled_entry(
            right, "SMTP Host", DEFAULT_SMTP_HOST, default=DEFAULT_SMTP_HOST
        )
        self.smtp_port_entry = self._labeled_entry(
            right, "SMTP Port", str(DEFAULT_SMTP_PORT), default=str(DEFAULT_SMTP_PORT)
        )

        ctk.CTkLabel(
            right,
            text="Encryption",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        self.encryption_menu = ctk.CTkOptionMenu(
            right,
            values=["STARTTLS (587)", "SSL (465)", "Auto", "None"],
            height=42,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            dropdown_fg_color=COLORS["surface"],
        )
        self.encryption_menu.pack(fill="x", pady=(0, 14))
        self.encryption_menu.set("STARTTLS (587)")

        self.verify_ssl_var = tk.BooleanVar(value=True)
        self.verify_ssl_check = ctk.CTkCheckBox(
            right,
            text="Verify SSL certificate",
            variable=self.verify_ssl_var,
            text_color=COLORS["text"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
        )
        self.verify_ssl_check.pack(anchor="w", pady=(0, 12))

        action_row = ctk.CTkFrame(card.body, fg_color="transparent")
        action_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        self.test_smtp_button = ctk.CTkButton(
            action_row,
            text="Test Connection",
            width=160,
            height=40,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._test_smtp_connection,
        )
        self.test_smtp_button.pack(side="left")

        self.smtp_status_label = ctk.CTkLabel(
            action_row,
            text="Fill the mailbox details, then test the connection before sending.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.smtp_status_label.pack(side="left", padx=(14, 0))

    def _build_recipients_card(self, parent, row: int) -> None:
        card = Card(
            parent,
            title="Recipient List",
            subtitle="Load an Excel file and choose the column that contains email addresses.",
            on_save=self._save_recipients,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 16))

        file_row = ctk.CTkFrame(card.body, fg_color="transparent")
        file_row.pack(fill="x", pady=(0, 12))

        self.excel_path_var = tk.StringVar()
        self.excel_entry = ctk.CTkEntry(
            file_row,
            textvariable=self.excel_path_var,
            placeholder_text="Select .xlsx file...",
            height=42,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
        )
        self.excel_entry.pack(side="left", fill="x", expand=True, padx=(0, 12))

        ctk.CTkButton(
            file_row,
            text="Browse",
            width=110,
            height=42,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            command=self._browse_excel,
        ).pack(side="left")

        meta_row = ctk.CTkFrame(card.body, fg_color="transparent")
        meta_row.pack(fill="x")
        meta_row.grid_columnconfigure(0, weight=1)

        col_frame = ctk.CTkFrame(meta_row, fg_color="transparent")
        col_frame.grid(row=0, column=0, sticky="ew", padx=(0, 12))

        ctk.CTkLabel(
            col_frame,
            text="Email Column",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        self.column_menu = ctk.CTkOptionMenu(
            col_frame,
            values=["Load Excel first..."],
            height=42,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            dropdown_fg_color=COLORS["surface_alt"],
            command=self._on_column_selected,
        )
        self.column_menu.pack(fill="x")

        ctk.CTkButton(
            meta_row,
            text="Load Recipients",
            width=160,
            height=42,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._load_recipients,
        ).grid(row=0, column=1, sticky="e")

        stats = ctk.CTkFrame(card.body, fg_color=COLORS["surface_alt"], corner_radius=12)
        stats.pack(fill="x", pady=(16, 12))

        self.recipient_count_label = ctk.CTkLabel(
            stats,
            text="0 recipients ready",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        )
        self.recipient_count_label.pack(fill="x", padx=16, pady=(14, 4))

        self.skipped_label = ctk.CTkLabel(
            stats,
            text="No file loaded yet",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.skipped_label.pack(fill="x", padx=16, pady=(0, 14))

        self.sent_count_label = ctk.CTkLabel(
            stats,
            text="Sent: 0  |  Pending: 0  |  Failed: 0",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.sent_count_label.pack(fill="x", padx=16, pady=(0, 14))

        self.preview_box = ctk.CTkTextbox(
            card.body,
            height=120,
            corner_radius=12,
            fg_color=COLORS["surface_alt"],
            border_color=COLORS["border"],
            border_width=1,
            text_color=COLORS["muted"],
            font=ctk.CTkFont(family="Consolas", size=12),
            activate_scrollbars=True,
        )
        self.preview_box.pack(fill="x")
        self.preview_box.insert("1.0", "Recipient preview will appear here...")
        self.preview_box.configure(state="disabled")

        self._column_names: list[str] = []

    def _build_compose_card(self, parent, row: int) -> None:
        card = Card(
            parent,
            title="Message",
            subtitle="Compose rich HTML emails with CC/BCC, attachments, and an optional signature.",
            on_save=self._save_message,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 16))

        ctk.CTkLabel(
            card.body,
            text="Subject",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        self.subject_entry = ctk.CTkEntry(
            card.body,
            placeholder_text="Your email subject",
            height=42,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
        )
        self.subject_entry.pack(fill="x", pady=(0, 14))

        self.cc_input = EmailTagInput(
            card.body,
            label="CC",
            placeholder="Add CC address and press Enter...",
        )
        self.cc_input.pack(fill="x")

        self.bcc_input = EmailTagInput(
            card.body,
            label="BCC",
            placeholder="Add BCC address and press Enter...",
        )
        self.bcc_input.pack(fill="x")

        self._build_attachments_section(card.body)
        self._build_signature_section(card.body)

        ctk.CTkLabel(
            card.body,
            text="Email Body",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        self.body_editor = HtmlEditor(card.body, colors=COLORS, height=360)
        self.body_editor.signature_renderer = self._render_signature_block
        self.body_editor.preview_builder = self._build_preview_html
        self.body_editor.pack(fill="x")
        self.body_editor.set_html(DEFAULT_BODY_HTML)

    def _build_attachments_section(self, parent) -> None:
        ctk.CTkLabel(
            parent,
            text="Attachments",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        actions = ctk.CTkFrame(parent, fg_color="transparent")
        actions.pack(fill="x", pady=(0, 8))

        ctk.CTkButton(
            actions,
            text="Add Files",
            width=120,
            height=36,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._browse_attachments,
        ).pack(side="left")

        ctk.CTkButton(
            actions,
            text="Clear All",
            width=100,
            height=36,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            command=self._clear_attachments,
        ).pack(side="left", padx=(8, 0))

        self.attachments_list = ctk.CTkFrame(
            parent,
            fg_color=COLORS["surface_alt"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        self.attachments_list.pack(fill="x", pady=(0, 14))

        self.attachments_empty = ctk.CTkLabel(
            self.attachments_list,
            text="No attachments yet. Click Add Files.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.attachments_empty.pack(fill="x", padx=14, pady=14)
        self._attachment_rows: list[ctk.CTkFrame] = []

    def _build_signature_section(self, parent) -> None:
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(0, 6))

        ctk.CTkLabel(
            header,
            text="Signature",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(side="left")

        self.signature_mode = tk.StringVar(value="off")
        for value, label in reversed(
            [("off", "Off"), ("bottom", "At bottom"), ("body", "Place in body (drag)")]
        ):
            ctk.CTkRadioButton(
                header,
                text=label,
                value=value,
                variable=self.signature_mode,
                command=self._on_signature_mode_change,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=COLORS["text"],
                fg_color=COLORS["accent"],
                hover_color=COLORS["accent_hover"],
                border_color=COLORS["border"],
                radiobutton_width=18,
                radiobutton_height=18,
            ).pack(side="right", padx=(12, 0))

        self.signature_editor = SignatureEditor(
            parent, colors=COLORS, on_logo_request=self._insert_logo_at_cursor
        )
        self.signature_editor.pack(fill="x", pady=(0, 6))
        self.signature_editor.set_content(DEFAULT_SIGNATURE_HTML)
        self.signature_editor.on_change = self._schedule_signature_refresh

        file_row = ctk.CTkFrame(parent, fg_color="transparent")
        file_row.pack(fill="x", pady=(0, 6))

        ctk.CTkButton(
            file_row,
            text="Upload Logo / Signature File",
            width=210,
            height=34,
            corner_radius=8,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._browse_signature_file,
        ).pack(side="left")

        ctk.CTkButton(
            file_row,
            text="Remove Logo",
            width=110,
            height=34,
            corner_radius=8,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            font=ctk.CTkFont(size=12),
            command=self._clear_signature_image,
        ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            file_row,
            text="Use Default Template",
            width=170,
            height=34,
            corner_radius=8,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["accent"],
            font=ctk.CTkFont(size=12),
            command=self._use_default_signature,
        ).pack(side="left", padx=(8, 0))

        self.signature_image_label = ctk.CTkLabel(
            parent,
            text="No signature image uploaded",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.signature_image_label.pack(fill="x", pady=(0, 4))


        ctk.CTkLabel(
            parent,
            text="Select text and use B / I / U / Color / Link. Click where the logo should go, then "
            "\"Insert Logo Here\". \"Place in body\" lets you drag the signature anywhere in the email.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 14))

    def _build_send_card(self, parent, row: int) -> None:
        card = Card(
            parent,
            title="Delivery",
            subtitle="Review progress and launch the campaign. Already-sent emails are skipped.",
            on_save=self._save_campaign,
        )
        card.grid(row=row, column=0, sticky="ew", pady=(0, 24))

        actions = ctk.CTkFrame(card.body, fg_color="transparent")
        actions.pack(fill="x", pady=(0, 12))

        self.send_button = ctk.CTkButton(
            actions,
            text="Start Sending",
            height=46,
            corner_radius=12,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            command=self._start_sending,
        )
        self.send_button.pack(side="left")

        self.stop_button = ctk.CTkButton(
            actions,
            text="Stop",
            height=46,
            width=120,
            corner_radius=12,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["danger"],
            border_width=1,
            border_color=COLORS["border"],
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self._request_stop,
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=(12, 0))

        wait_box = ctk.CTkFrame(actions, fg_color="transparent")
        wait_box.pack(side="left", padx=(16, 0))
        ctk.CTkLabel(
            wait_box,
            text="Wait between emails (seconds)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["muted"],
            anchor="w",
        ).pack(anchor="w")
        self.wait_seconds_entry = ctk.CTkEntry(
            wait_box,
            width=90,
            height=36,
            corner_radius=10,
            border_color=COLORS["border"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
        )
        self.wait_seconds_entry.pack(anchor="w", pady=(4, 0))
        self.wait_seconds_entry.insert(0, "1")

        ctk.CTkButton(
            actions,
            text="Reset Campaign",
            height=46,
            width=150,
            corner_radius=12,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["warning"],
            border_width=1,
            border_color=COLORS["border"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._reset_campaign,
        ).pack(side="left", padx=(12, 0))

        self.progress = ctk.CTkProgressBar(
            card.body,
            height=10,
            corner_radius=8,
            progress_color=COLORS["accent"],
            fg_color=COLORS["surface_alt"],
        )
        self.progress.pack(fill="x", pady=(0, 8))
        self.progress.set(0)

        self.status_label = ctk.CTkLabel(
            card.body,
            text="Ready to send",
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.status_label.pack(fill="x", pady=(0, 10))

        self.log_box = ctk.CTkTextbox(
            card.body,
            height=180,
            corner_radius=12,
            fg_color=COLORS["surface_alt"],
            border_color=COLORS["border"],
            border_width=1,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family="Consolas", size=12),
            activate_scrollbars=True,
        )
        self.log_box.pack(fill="x")
        self.log_box.configure(state="disabled")

    def _pending_recipients(self) -> list[str]:
        return SessionStore.pending_recipients(self.recipients, self.sent_recipients)

    def _encryption_value(self) -> str:
        label = (self.encryption_menu.get() or "").strip().lower()
        if label.startswith("ssl"):
            return "ssl"
        if label.startswith("starttls"):
            return "starttls"
        if label.startswith("none"):
            return "none"
        return "auto"

    def _set_encryption_menu(self, encryption: str) -> None:
        value = (encryption or "auto").strip().lower()
        mapping = {
            "ssl": "SSL (465)",
            "starttls": "STARTTLS (587)",
            "none": "None",
            "auto": "Auto",
        }
        self.encryption_menu.set(mapping.get(value, "Auto"))

    def _current_provider(self) -> str:
        return provider_key_from_label(self.provider_menu.get())

    def _account_settings(self) -> dict:
        sender = self.sender_entry.get().strip()
        provider = self._current_provider()
        username = self.smtp_username_entry.get().strip() or sender
        host = self.smtp_host_entry.get().strip()
        if not host:
            defaults = apply_provider_defaults(provider, sender)
            host = defaults["smtp_host"] or DEFAULT_SMTP_HOST
        port_text = self.smtp_port_entry.get().strip() or str(DEFAULT_SMTP_PORT)
        return {
            "provider": provider,
            "sender": sender,
            "from_name": self.from_name_entry.get().strip(),
            "reply_to": self.reply_to_entry.get().strip(),
            "smtp_username": username,
            "app_password": self.password_entry.get(),
            "smtp_host": host,
            "smtp_port": port_text,
            "encryption": self._encryption_value(),
            "verify_ssl": bool(self.verify_ssl_var.get()),
        }

    def _apply_provider_to_form(self, provider: str, *, fill_host: bool = True) -> None:
        sender = self.sender_entry.get().strip()
        current_host = self.smtp_host_entry.get().strip()
        defaults = apply_provider_defaults(provider, sender, keep_custom_host=current_host)
        self.password_label.configure(text=defaults["password_label"])
        self.provider_help.configure(
            text=defaults["help"] + " Click How to get these settings for the full steps."
        )
        if fill_host:
            if defaults["smtp_host"]:
                self.smtp_host_entry.delete(0, "end")
                self.smtp_host_entry.insert(0, defaults["smtp_host"])
            self.smtp_port_entry.delete(0, "end")
            self.smtp_port_entry.insert(0, str(defaults["smtp_port"]))
            self._set_encryption_menu(defaults["encryption"])
        if sender and not self.smtp_username_entry.get().strip():
            self.smtp_username_entry.delete(0, "end")
            self.smtp_username_entry.insert(0, sender)

    def _show_provider_guide(self) -> None:
        provider = self._current_provider()
        guide = provider_guide(provider)
        if self._guide_window is not None:
            try:
                self._guide_window.destroy()
            except Exception:
                pass
            self._guide_window = None

        window = ctk.CTkToplevel(self)
        self._guide_window = window
        window.title(guide["title"])
        window.geometry("760x680")
        window.minsize(640, 520)
        window.configure(fg_color=COLORS["bg"])
        window.transient(self)

        def _make_modal() -> None:
            if not window.winfo_exists():
                return
            try:
                window.lift()
                window.focus_force()
                window.grab_set()
            except tk.TclError:
                window.after(80, _make_modal)

        window.after(80, _make_modal)

        header = ctk.CTkFrame(window, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 8))
        ctk.CTkLabel(
            header,
            text=guide["title"],
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            header,
            text=guide["intro"],
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=COLORS["muted"],
            anchor="w",
            justify="left",
            wraplength=700,
        ).pack(fill="x", pady=(8, 0))

        body = ctk.CTkTextbox(
            window,
            corner_radius=12,
            fg_color=COLORS["surface"],
            border_color=COLORS["border"],
            border_width=1,
            text_color=COLORS["text"],
            font=ctk.CTkFont(family="Segoe UI", size=13),
            wrap="word",
        )
        body.pack(fill="both", expand=True, padx=24, pady=(8, 12))
        body.insert("1.0", format_provider_guide(provider))
        body.configure(state="disabled")

        ctk.CTkButton(
            window,
            text="Close",
            width=120,
            height=40,
            corner_radius=10,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=lambda: _on_close(),
        ).pack(pady=(0, 20))

        def _on_close() -> None:
            self._guide_window = None
            if window.winfo_exists():
                window.destroy()

        window.protocol("WM_DELETE_WINDOW", _on_close)

    def _on_provider_changed(self, _label: str | None = None) -> None:
        if self._loading_session:
            provider = self._current_provider()
            defaults = apply_provider_defaults(provider, self.sender_entry.get().strip())
            self.password_label.configure(text=defaults["password_label"])
            self.provider_help.configure(
                text=defaults["help"] + " Click How to get these settings for the full steps."
            )
            return
        self._apply_provider_to_form(self._current_provider(), fill_host=True)
        self._show_provider_guide()

    def _on_sender_focus_out(self, _event=None) -> None:
        if self._loading_session:
            return
        sender = self.sender_entry.get().strip()
        if not sender:
            return
        guessed = guess_provider_from_email(sender)
        current = self._current_provider()
        if guessed and guessed in ALLOWED_PROVIDERS and current in ALLOWED_PROVIDERS and guessed != current:
            self.provider_menu.set(provider_label(guessed))
            self._apply_provider_to_form(guessed, fill_host=True)
            return
        if current == "cpanel":
            self._apply_provider_to_form("cpanel", fill_host=True)
        elif sender and not self.smtp_username_entry.get().strip():
            self.smtp_username_entry.insert(0, sender)

    def _save_account(self, *, silent: bool = False) -> None:
        self.session.update_section("account", self._account_settings())
        self.session.save_section("account")
        if not silent:
            messagebox.showinfo("Saved", "Mailbox settings saved.")

    def _test_smtp_connection(self) -> None:
        if self._testing_smtp or self._sending:
            return
        settings = self._account_settings()
        if not settings["sender"]:
            messagebox.showwarning("Incomplete Setup", "Sender email is required.")
            return
        if not is_valid_email(settings["sender"]):
            messagebox.showwarning("Incomplete Setup", "Sender email is not valid.")
            return
        if not settings["app_password"]:
            messagebox.showwarning("Incomplete Setup", "Mailbox password is required.")
            return
        try:
            port = int(settings["smtp_port"])
        except ValueError:
            messagebox.showwarning("Incomplete Setup", "SMTP port must be a number.")
            return
        if settings["reply_to"] and not is_valid_email(settings["reply_to"]):
            messagebox.showwarning("Incomplete Setup", "Reply-To email is not valid.")
            return

        self._testing_smtp = True
        self.test_smtp_button.configure(state="disabled")
        self.smtp_status_label.configure(text="Testing connection...", text_color=COLORS["muted"])

        def worker() -> None:
            try:
                message = test_smtp_login(
                    host=settings["smtp_host"],
                    port=port,
                    username=smtp_login_username(settings["sender"], settings["smtp_username"]),
                    password=normalize_password(settings["app_password"], settings["provider"]),
                    encryption=settings["encryption"],
                    verify_ssl=settings["verify_ssl"],
                )
                self.after(0, lambda msg=message: self._finish_smtp_test(True, msg))
            except Exception as exc:
                error_text = str(exc)
                self.after(0, lambda msg=error_text: self._finish_smtp_test(False, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_smtp_test(self, ok: bool, message: str) -> None:
        self._testing_smtp = False
        if self._closing:
            return
        self.test_smtp_button.configure(state="normal")
        if ok:
            self.smtp_status_label.configure(text=message, text_color=COLORS["success"])
            self._save_account(silent=True)
            messagebox.showinfo("Connection OK", message)
        else:
            self.smtp_status_label.configure(text="Connection failed.", text_color=COLORS["danger"])
            messagebox.showerror("Connection Failed", message)

    def _save_recipients(self, *, silent: bool = False) -> None:
        self.session.update_section(
            "recipients",
            {
                "excel_path": self.excel_path_var.get().strip(),
                "column_name": self.column_menu.get(),
                "all_recipients": self.recipients,
                "skipped_invalid": self.skipped_invalid,
            },
        )
        self.session.save_section("recipients")
        if not silent:
            messagebox.showinfo("Saved", "Recipient list saved.")

    def _save_message(self, *, silent: bool = False) -> None:
        self.session.update_section(
            "message",
            {
                "subject": self.subject_entry.get().strip(),
                "body_html": self.body_editor.get_html(),
                "cc": self.cc_input.get_emails(),
                "bcc": self.bcc_input.get_emails(),
                "attachments": list(self.attachment_paths),
                "signature_enabled": self._signature_on(),
                "signature_mode": self.signature_mode.get(),
                "template_version": TEMPLATE_VERSION,
                "signature_html": self.signature_editor.get_html(),
                "signature_image": (
                    DEFAULT_LOGO_KEY
                    if self.signature_image_path and self.signature_image_path == default_logo_path()
                    else self.signature_image_path
                ),
            },
        )
        self.session.save_section("message")
        if not silent:
            messagebox.showinfo("Saved", "Message saved.")

    # ------------------------------------------------------------------
    # Signature placement / preview helpers
    # ------------------------------------------------------------------
    def _signature_on(self) -> bool:
        return self.signature_mode.get() in {"bottom", "body"}

    def _set_signature_mode(self, mode: str) -> None:
        self.signature_mode.set(mode)
        self._on_signature_mode_change()

    def _on_signature_mode_change(self) -> None:
        if self.signature_mode.get() == "body":
            if self.body_editor.has_signature_block():
                self.body_editor.refresh_signature_block()
            else:
                self.body_editor.insert_signature_block()
        else:
            self.body_editor.remove_signature_block()

    def _schedule_signature_refresh(self) -> None:
        if self._sig_refresh_job is not None:
            self.after_cancel(self._sig_refresh_job)
        self._sig_refresh_job = self.after(400, self._run_signature_refresh)

    def _run_signature_refresh(self) -> None:
        self._sig_refresh_job = None
        self.body_editor.refresh_signature_block()

    def _signature_image_info(self, max_width: int = LOGO_MAX_WIDTH, max_height: int = LOGO_MAX_HEIGHT):
        """Return (path, (w, h)) for the signature image scaled to fit, or ("", None)."""
        path = self.signature_image_path
        if not path or not Path(path).exists():
            return "", None
        if Image is None:
            return path, None
        try:
            with Image.open(path) as img:
                width, height = img.size
        except Exception:
            return path, None
        scale = min(1.0, max_width / max(width, 1), max_height / max(height, 1))
        return path, (max(1, int(width * scale)), max(1, int(height * scale)))

    def _load_scaled_image(self, max_width: int, max_height: int):
        path, size = self._signature_image_info(max_width, max_height)
        if not path or size is None or Image is None:
            return None
        try:
            with Image.open(path) as img:
                return img.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        except Exception:
            return None

    def _logo_photo(self):
        """Tk image of the logo at the size it will have in the email."""
        if ImageTk is None:
            return None
        pil = self._load_scaled_image(LOGO_MAX_WIDTH, LOGO_MAX_HEIGHT)
        return ImageTk.PhotoImage(pil) if pil is not None else None

    def _sync_logo(self, place_if_missing: bool = False) -> None:
        photo = self._logo_photo()
        self._logo_photo_ref = photo
        self.signature_editor.set_logo_photo(photo)
        if photo is None:
            self.signature_editor.remove_logo()
        elif place_if_missing and not self.signature_editor.has_logo_position():
            self.signature_editor.insert_logo("end")

    def _use_default_signature(self) -> None:
        """Logo-only signature + company closing text placed in the body."""
        self.signature_image_path = default_logo_path()
        self._refresh_signature_image_label()
        self._sync_logo()
        self.signature_editor.set_content(DEFAULT_SIGNATURE_HTML)
        self._add_closing_to_body()

    def _add_closing_to_body(self) -> None:
        """Append the closing text (with the logo between name and phone) to the body."""
        body = self.body_editor
        current = strip_signature_marker(body.get_html() if not body.is_empty() else "")
        if _CLOSING_KEY_TEXT in html_to_plain(current):
            current_has_closing = True
        else:
            current_has_closing = False
        self.signature_mode.set("body")
        if current_has_closing:
            # Closing already there: just make sure the logo block exists.
            if not body.has_signature_block():
                body.insert_signature_block("end")
            else:
                body.refresh_signature_block()
            return
        html_out = f"{current}<br>{DEFAULT_BODY_CLOSING_HTML}" if current else DEFAULT_BODY_HTML
        body.set_html(html_out)

    def _insert_logo_at_cursor(self) -> None:
        if not self.signature_image_path:
            self._browse_signature_file(images_only=True)
            if not self.signature_image_path:
                return
        if getattr(self, "_logo_photo_ref", None) is None:
            self._sync_logo()
        self.signature_editor.insert_logo()

    def _render_signature_block(self, parent) -> None:
        """Fill the draggable block in the body editor with the real signature."""
        self.signature_editor.render_into(parent)

    def _apply_signature(
        self, body_plain: str, body_html: str, *, for_preview: bool = False
    ) -> tuple[str, str, str]:
        """Insert the signature (at the marker or bottom). Returns (plain, html, image_path)."""
        signature = self.signature_editor.get_html()
        image_path, image_size = self._signature_image_info()
        image_name = Path(image_path).name if image_path else "signature"
        kwargs = {
            "signature_image_name": image_name,
            "signature_image_size": image_size,
        }
        if image_path:
            if for_preview:
                kwargs["signature_image_src"] = image_path
            else:
                kwargs["signature_image_cid"] = SIGNATURE_IMAGE_CID
        kwargs["signature_html"] = signature
        if self.signature_mode.get() != "body":
            body_plain = strip_signature_marker(body_plain)
            body_html = strip_signature_marker(body_html)
        plain, html_out = append_signature(body_plain, body_html, **kwargs)
        return plain, html_out, image_path

    @staticmethod
    def _email_wrapper(html_body: str) -> str:
        return f'<div style="line-height:1.5;">{html_body}</div>' if html_body else html_body

    def _build_preview_html(self, body_html: str) -> str:
        if not self._signature_on():
            return self._email_wrapper(strip_signature_marker(body_html))
        _plain, html_out, _img = self._apply_signature("", body_html, for_preview=True)
        return self._email_wrapper(html_out)

    def _browse_signature_file(self, images_only: bool = False) -> None:
        image_types = [("Images", "*.png *.jpg *.jpeg *.gif *.webp *.bmp")]
        path = filedialog.askopenfilename(
            title="Select logo image" if images_only else "Select logo or signature file",
            filetypes=image_types if images_only else [
                ("Signature files", "*.png *.jpg *.jpeg *.gif *.webp *.bmp *.txt *.html *.htm"),
                ("Images", "*.png *.jpg *.jpeg *.gif *.webp *.bmp"),
                ("Text / HTML", "*.txt *.html *.htm"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return

        file_path = Path(path)
        suffix = file_path.suffix.lower()

        if suffix in IMAGE_EXTENSIONS:
            self.signature_image_path = trimmed_logo(str(file_path.resolve()))
            self._refresh_signature_image_label()
            self._sync_logo(place_if_missing=not images_only)
            if not self._signature_on():
                self._set_signature_mode("bottom")
            self.body_editor.refresh_signature_block()
            return

        if suffix in SIGNATURE_TEXT_EXTENSIONS:
            try:
                content = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = file_path.read_text(encoding="latin-1")
            except OSError as exc:
                messagebox.showerror("Signature File", str(exc))
                return

            self.signature_editor.set_content(content)
            if not self._signature_on():
                self._set_signature_mode("bottom")
            self.body_editor.refresh_signature_block()
            messagebox.showinfo(
                "Signature Loaded",
                f"Loaded text/HTML signature from:\n{file_path.name}",
            )
            return

        messagebox.showwarning(
            "Unsupported File",
            "Please upload an image (.png, .jpg, .gif, .webp) or a .txt / .html file.",
        )

    def _clear_signature_image(self) -> None:
        if not self.signature_image_path:
            return
        self.signature_image_path = ""
        self._refresh_signature_image_label()
        self._sync_logo()
        self.body_editor.refresh_signature_block()

    def _refresh_signature_image_label(self) -> None:
        if self.signature_image_path and Path(self.signature_image_path).exists():
            name = Path(self.signature_image_path).name
            size = Path(self.signature_image_path).stat().st_size
            size_kb = size / 1024
            size_label = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb / 1024:.1f} MB"
            self.signature_image_label.configure(
                text=f"Image: {name}  ({size_label})",
                text_color=COLORS["success"],
            )
        else:
            self.signature_image_path = ""
            self.signature_image_label.configure(
                text="No signature image uploaded",
                text_color=COLORS["muted"],
            )

    def _browse_attachments(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select attachments",
            filetypes=[
                ("All files", "*.*"),
                ("PDF", "*.pdf"),
                ("Images", "*.png *.jpg *.jpeg *.gif *.webp"),
                ("Documents", "*.doc *.docx *.xls *.xlsx *.ppt *.pptx *.txt"),
            ],
        )
        if not paths:
            return
        existing = {Path(path).resolve() for path in self.attachment_paths}
        for path in paths:
            resolved = Path(path).resolve()
            if resolved not in existing:
                self.attachment_paths.append(str(resolved))
                existing.add(resolved)
        self._refresh_attachments_view()

    def _clear_attachments(self) -> None:
        if not self.attachment_paths:
            return
        if messagebox.askyesno("Clear Attachments", "Remove all attachments?"):
            self.attachment_paths = []
            self._refresh_attachments_view()

    def _remove_attachment(self, path: str) -> None:
        self.attachment_paths = [item for item in self.attachment_paths if item != path]
        self._refresh_attachments_view()

    def _refresh_attachments_view(self) -> None:
        for row in self._attachment_rows:
            row.destroy()
        self._attachment_rows.clear()

        if not self.attachment_paths:
            self.attachments_empty.pack(fill="x", padx=14, pady=14)
            return

        self.attachments_empty.pack_forget()
        for path in self.attachment_paths:
            row = ctk.CTkFrame(self.attachments_list, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=4)
            self._attachment_rows.append(row)

            name = Path(path).name
            size = Path(path).stat().st_size if Path(path).exists() else 0
            size_kb = size / 1024
            size_label = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb / 1024:.1f} MB"

            ctk.CTkLabel(
                row,
                text=f"{name}  ({size_label})",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=COLORS["text"],
                anchor="w",
            ).pack(side="left", fill="x", expand=True, padx=(4, 8))

            ctk.CTkButton(
                row,
                text="Remove",
                width=80,
                height=28,
                corner_radius=8,
                fg_color=COLORS["surface"],
                hover_color=COLORS["danger"],
                border_width=1,
                border_color=COLORS["border"],
                font=ctk.CTkFont(size=11),
                command=lambda p=path: self._remove_attachment(p),
            ).pack(side="right")

    def _wait_seconds_text(self) -> str:
        return (self.wait_seconds_entry.get() or "").strip() or "1"

    def _parse_wait_seconds(self) -> float:
        value = float(self._wait_seconds_text())
        if value < 0:
            raise ValueError("Wait must be 0 or more seconds.")
        if value > 3600:
            raise ValueError("Wait cannot be more than 3600 seconds.")
        return value

    def _save_campaign(self) -> None:
        self.session.update_section(
            "campaign",
            {
                "sent": self.sent_recipients,
                "failed": self.failed_recipients,
                "wait_seconds": self._wait_seconds_text(),
            },
        )
        self.session.save_section("campaign")
        messagebox.showinfo("Saved", "Campaign progress saved.")

    def _persist_campaign(self) -> None:
        self.session.update_section(
            "campaign",
            {
                "sent": self.sent_recipients,
                "failed": self.failed_recipients,
                "wait_seconds": self._wait_seconds_text(),
            },
        )
        self.session.save_section("campaign")

    def _load_session(self) -> None:
        self._loading_session = True
        try:
            account = self.session.get_section("account")
            saved_provider = account.get("provider") or DEFAULT_PROVIDER
            provider = saved_provider if saved_provider in ALLOWED_PROVIDERS else DEFAULT_PROVIDER
            self.provider_menu.set(provider_label(provider))
            defaults = apply_provider_defaults(provider, account.get("sender") or "")
            if saved_provider not in ALLOWED_PROVIDERS:
                account = dict(account)
                account["smtp_host"] = defaults["smtp_host"]
                account["smtp_port"] = str(defaults["smtp_port"])
                account["encryption"] = defaults["encryption"]
            self.password_label.configure(text=defaults["password_label"])
            self.provider_help.configure(
                text=defaults["help"] + " Click How to get these settings for the full steps."
            )
            if account.get("sender"):
                self.sender_entry.insert(0, account["sender"])
            if account.get("from_name"):
                self.from_name_entry.insert(0, account["from_name"])
            if account.get("reply_to"):
                self.reply_to_entry.insert(0, account["reply_to"])
            username = account.get("smtp_username") or account.get("sender") or ""
            if username:
                self.smtp_username_entry.insert(0, username)
            if account.get("app_password"):
                self.password_entry.insert(0, account["app_password"])
            if account.get("smtp_host"):
                self.smtp_host_entry.delete(0, "end")
                self.smtp_host_entry.insert(0, account["smtp_host"])
            if account.get("smtp_port"):
                self.smtp_port_entry.delete(0, "end")
                self.smtp_port_entry.insert(0, str(account["smtp_port"]))
            self._set_encryption_menu(account.get("encryption") or defaults["encryption"])
            self.verify_ssl_var.set(bool(account.get("verify_ssl", True)))
        finally:
            self._loading_session = False

        recipients = self.session.get_section("recipients")
        if recipients.get("excel_path"):
            self.excel_path_var.set(recipients["excel_path"])
            self._load_columns_only()
            column_name = recipients.get("column_name", "")
            if column_name and column_name in self._column_names:
                self.column_menu.set(column_name)
            if Path(recipients["excel_path"]).exists():
                self._load_recipients(silent=True)
            elif recipients.get("all_recipients"):
                self.recipients = list(recipients["all_recipients"])
                self.skipped_invalid = list(recipients.get("skipped_invalid", []))

        message = self.session.get_section("message")
        if message.get("subject"):
            self.subject_entry.insert(0, message["subject"])
        saved_body = message.get("body_html") or ""
        if saved_body:
            self.body_editor.set_html(saved_body)
        self.cc_input.set_emails(list(message.get("cc", [])))
        self.bcc_input.set_emails(list(message.get("bcc", [])))
        self.attachment_paths = [
            path for path in message.get("attachments", []) if Path(path).exists()
        ]
        self._refresh_attachments_view()
        mode = message.get("signature_mode") or (
            "bottom" if message.get("signature_enabled") else "off"
        )
        image_path = message.get("signature_image", DEFAULT_LOGO_KEY) or ""
        if image_path == DEFAULT_LOGO_KEY or (image_path and not Path(image_path).exists()):
            # Bundled logo, or a saved logo that no longer exists on this PC.
            image_path = default_logo_path()
        self.signature_image_path = trimmed_logo(image_path) if image_path else ""
        self._refresh_signature_image_label()
        self._sync_logo()
        signature_html = message.get("signature_html", "")
        has_text = bool(html_to_plain(signature_html.replace("{{LOGO}}", "")).strip())
        outdated = int(message.get("template_version") or 0) < TEMPLATE_VERSION
        migrate = outdated or _CLOSING_KEY_TEXT in html_to_plain(signature_html)
        if outdated and message.get("signature_image") not in (None, "", DEFAULT_LOGO_KEY):
            # Saved from an older build: switch to the company logo as well.
            self.signature_image_path = default_logo_path()
            self._refresh_signature_image_label()
            self._sync_logo()
        if not has_text or migrate:
            # Logo-only signature (the closing text belongs in the body).
            signature_html = DEFAULT_SIGNATURE_HTML
            if message.get("signature_image") in (None, "", DEFAULT_LOGO_KEY):
                self.signature_image_path = default_logo_path()
                self._refresh_signature_image_label()
                self._sync_logo()
        if signature_html:
            self.signature_editor.set_content(signature_html)
            if self.signature_image_path and "{{LOGO}}" not in signature_html:
                self._sync_logo(place_if_missing=True)
        self.signature_mode.set(mode)
        if migrate:
            self._add_closing_to_body()
            mode = "body"
        elif mode == "body":
            if self.body_editor.has_signature_block():
                self.body_editor.refresh_signature_block()
            else:
                self.body_editor.insert_signature_block("end")
        else:
            self.body_editor.remove_signature_block()

        campaign = self.session.get_section("campaign")
        self.sent_recipients = list(campaign.get("sent", []))
        self.failed_recipients = list(campaign.get("failed", []))
        wait_seconds = str(campaign.get("wait_seconds") or "1")
        self.wait_seconds_entry.delete(0, "end")
        self.wait_seconds_entry.insert(0, wait_seconds)

        self._update_recipient_preview()
        pending = self._pending_recipients()
        if self.recipients:
            self._append_log(
                f"Session restored: {len(self.sent_recipients)} sent, "
                f"{len(pending)} pending, {len(self.failed_recipients)} failed."
            )

    def _reset_campaign(self) -> None:
        if not messagebox.askyesno(
            "Reset Campaign",
            "Clear sent and failed history? All recipients will become pending again.",
        ):
            return
        self.sent_recipients = []
        self.failed_recipients = []
        self._persist_campaign()
        self._update_recipient_preview()
        self._append_log("Campaign progress reset. All recipients are pending again.")

    def _browse_excel(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Excel file",
            filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
        )
        if path:
            self.excel_path_var.set(path)
            self._load_columns_only()

    def _load_columns_only(self) -> None:
        path_text = self.excel_path_var.get().strip()
        if not path_text:
            return

        try:
            workbook = load_workbook(Path(path_text))
            sheet = workbook.active
            self._column_names = list_columns(sheet)
            workbook.close()
            self.column_menu.configure(values=self._column_names)
            self.column_menu.set(self._column_names[0])
        except Exception as exc:
            messagebox.showerror("Excel Error", str(exc))

    def _on_column_selected(self, _value: str) -> None:
        if self.excel_path_var.get().strip():
            self._load_recipients()

    def _load_recipients(self, *, silent: bool = False) -> bool:
        path_text = self.excel_path_var.get().strip()
        if not path_text:
            if not silent:
                messagebox.showwarning("Missing File", "Please select an Excel file first.")
            return False

        column_name = self.column_menu.get()
        if column_name == "Load Excel first..." or not self._column_names:
            self._load_columns_only()
            column_name = self.column_menu.get()

        try:
            column_index = self._column_names.index(column_name)
        except ValueError:
            if not silent:
                messagebox.showerror("Column Error", "Please choose a valid email column.")
            return False

        self.skipped_invalid = []

        try:
            workbook = load_workbook(Path(path_text))
            sheet = workbook.active
            self.recipients, self._recipient_stats = collect_recipients(
                sheet,
                column_index,
                on_invalid=lambda email: self.skipped_invalid.append(email),
            )
            workbook.close()
        except Exception as exc:
            if silent:
                self._append_log(f"Could not reload Excel: {exc}")
            else:
                messagebox.showerror("Excel Error", str(exc))
            return False

        recipient_lower = {email.lower() for email in self.recipients}
        self.sent_recipients = [
            email for email in self.sent_recipients if email.lower() in recipient_lower
        ]
        self.failed_recipients = [
            email for email in self.failed_recipients if email.lower() in recipient_lower
        ]
        self._persist_campaign()

        self._update_recipient_preview()
        self._save_recipients(silent=True)

        stats = self._recipient_stats
        summary = (
            f"Loaded {len(self.recipients)} unique email(s) from {stats['rows_scanned']} row(s) "
            f"in column '{column_name}'."
        )
        if stats["duplicates"]:
            summary += f" {stats['duplicates']} duplicate(s) skipped."
        if self.skipped_invalid:
            summary += f" {len(self.skipped_invalid)} invalid skipped."

        if silent:
            self._append_log(summary)
        else:
            self._append_log(summary)
            messagebox.showinfo("Recipients Loaded", summary)
        return True

    def _update_recipient_preview(self) -> None:
        pending = self._pending_recipients()
        total = len(self.recipients)
        sent_count = len(self.sent_recipients)
        failed_count = len(self.failed_recipients)
        pending_count = len(pending)

        self.recipient_count_label.configure(
            text=(
                f"{total} unique recipient{'s' if total != 1 else ''}"
                f" from {self._recipient_stats.get('rows_scanned', 0)} row(s)"
            ),
            text_color=COLORS["success"] if total else COLORS["warning"],
        )

        if self.skipped_invalid:
            skipped_text = f"{len(self.skipped_invalid)} invalid address(es) skipped"
        elif total:
            stats = self._recipient_stats
            parts = [f"{stats.get('rows_scanned', 0)} rows scanned"]
            if stats.get("duplicates"):
                parts.append(f"{stats['duplicates']} duplicates removed")
            skipped_text = ", ".join(parts)
        else:
            skipped_text = "No file loaded yet"
        self.skipped_label.configure(text=skipped_text)

        self.sent_count_label.configure(
            text=f"Sent: {sent_count}  |  Pending: {pending_count}  |  Failed: {failed_count}",
            text_color=COLORS["success"] if pending_count == 0 and sent_count else COLORS["muted"],
        )

        lines: list[str] = []
        if self.sent_recipients:
            lines.append("--- Already Sent ---")
            lines.extend(self.sent_recipients[:10])
            if len(self.sent_recipients) > 10:
                lines.append(f"... and {len(self.sent_recipients) - 10} more sent")
            lines.append("")

        if pending:
            lines.append("--- Pending ---")
            lines.extend(pending[:15])
            if len(pending) > 15:
                lines.append(f"... and {len(pending) - 15} more pending")
        elif total:
            lines.append("All recipients have been sent.")
        else:
            lines.append("Recipient preview will appear here...")

        text = "\n".join(lines)
        self.preview_box.configure(state="normal")
        self.preview_box.delete("1.0", "end")
        self.preview_box.insert("1.0", text)
        self.preview_box.configure(state="disabled")

    def _append_log(self, message: str) -> None:
        if self._closing:
            return
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", message + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except tk.TclError:
            pass

    def _validate_form(self) -> tuple[bool, str]:
        if not self.sender_entry.get().strip():
            return False, "Sender email is required."
        if not is_valid_email(self.sender_entry.get().strip()):
            return False, "Sender email is not valid."
        if not self.password_entry.get():
            return False, "Mailbox password is required."
        reply_to = self.reply_to_entry.get().strip()
        if reply_to and not is_valid_email(reply_to):
            return False, "Reply-To email is not valid."
        if not self.smtp_host_entry.get().strip():
            return False, "SMTP host is required."
        if not self.excel_path_var.get().strip():
            return False, "Please select an Excel file."
        if not self.recipients:
            return False, "Load at least one valid recipient."
        if not self._pending_recipients():
            return False, "All recipients have already been sent. Reset campaign to send again."
        if not self.subject_entry.get().strip():
            return False, "Email subject is required."
        if self.body_editor.is_empty():
            return False, "Email body is required."

        try:
            int(self.smtp_port_entry.get().strip())
        except ValueError:
            return False, "SMTP port must be a number."

        try:
            self._parse_wait_seconds()
        except ValueError:
            return False, "Wait between emails must be a number of seconds, from 0 to 3600."

        return True, ""

    def _start_sending(self) -> None:
        if self._sending:
            return

        valid, error = self._validate_form()
        if not valid:
            messagebox.showwarning("Incomplete Setup", error)
            return

        pending = self._pending_recipients()
        missing = [path for path in self.attachment_paths if not Path(path).exists()]
        if missing:
            messagebox.showerror(
                "Missing Attachments",
                "These attachment files were not found:\n\n" + "\n".join(missing[:8]),
            )
            return

        cc_count = len(self.cc_input.get_emails())
        bcc_count = len(self.bcc_input.get_emails())
        attach_count = len(self.attachment_paths)
        extras = []
        if cc_count:
            extras.append(f"{cc_count} CC")
        if bcc_count:
            extras.append(f"{bcc_count} BCC")
        if attach_count:
            extras.append(f"{attach_count} attachment(s)")
        if self._signature_on():
            extras.append(
                "signature in body" if self.signature_mode.get() == "body" else "signature at bottom"
            )
        if self.signature_image_path:
            extras.append("signature image")
        extra_text = f"\nAlso: {', '.join(extras)}" if extras else ""

        if self._signature_on() and self.signature_image_path:
            if not Path(self.signature_image_path).exists():
                messagebox.showerror(
                    "Missing Signature Image",
                    f"Signature image not found:\n{self.signature_image_path}",
                )
                return

        body_html = (self.body_editor.get_html() or "").strip()
        body_plain = (self.body_editor.get_plain_text() or "").strip()
        if not body_html and body_plain:
            escaped = (
                body_plain.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("\n", "<br>")
            )
            body_html = f"<p>{escaped}</p>"
        if not body_plain and body_html:
            body_plain = html_to_plain(body_html)

        if not body_plain and not body_html:
            messagebox.showwarning(
                "Empty Body",
                "Email body is empty. Type your message in the Email Body editor "
                "(not only the signature box), then send again.",
            )
            return

        if not messagebox.askyesno(
            "Confirm Send",
            f"Send to {len(pending)} pending recipient(s)?\n"
            f"({len(self.sent_recipients)} already sent will be skipped)\n"
            f"Wait between emails: {self._parse_wait_seconds():g} second(s)"
            f"{extra_text}",
        ):
            return

        self._save_account(silent=True)
        self._save_message(silent=True)
        self._save_recipients(silent=True)

        inline_images: dict[str, str] = {}
        if self._signature_on():
            body_plain, body_html, image_path = self._apply_signature(body_plain, body_html)
            if image_path:
                inline_images[SIGNATURE_IMAGE_CID] = image_path
        else:
            body_plain = strip_signature_marker(body_plain)
            body_html = strip_signature_marker(body_html)
        body_html = self._email_wrapper(body_html)

        self._stop_requested = False
        self._sending = True
        self.send_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.progress.set(0)
        self.status_label.configure(text="Starting delivery...", text_color=COLORS["muted"])

        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

        pending = list(self._pending_recipients())
        cc = self.cc_input.get_emails()
        bcc = self.bcc_input.get_emails()
        attachments = list(self.attachment_paths)
        account = self._account_settings()
        subject = self.subject_entry.get().strip()
        wait_seconds = self._parse_wait_seconds()

        self._append_log(
            f"Preparing message ({len(body_plain)} plain chars, "
            f"{len(body_html)} html chars, "
            f"{len(inline_images)} inline image(s), "
            f"{len(attachments)} attachment(s))."
        )
        self._append_log(
            f"Mailbox: {account['sender']} via {account['smtp_host']}:{account['smtp_port']} "
            f"({account['encryption']})."
        )
        self._append_log(f"Wait between emails: {wait_seconds:g} second(s).")

        thread = threading.Thread(
            target=self._send_worker,
            args=(
                body_html,
                body_plain,
                pending,
                cc,
                bcc,
                attachments,
                inline_images,
                account,
                subject,
                wait_seconds,
            ),
            daemon=True,
        )
        thread.start()

    def _request_stop(self) -> None:
        if self._sending:
            self._stop_requested = True
            self.status_label.configure(text="Stopping after current email...", text_color=COLORS["warning"])
            self._append_log("Stop requested. Finishing current send...")

    def _send_worker(
        self,
        body_html: str,
        body_plain: str,
        pending: list[str],
        cc: list[str],
        bcc: list[str],
        attachments: list[str],
        inline_images: dict[str, str],
        settings: dict,
        subject: str,
        wait_seconds: float,
    ) -> None:
        sender = settings["sender"]
        app_password = settings["app_password"]
        smtp_host = settings["smtp_host"] or DEFAULT_SMTP_HOST
        smtp_port = int(settings["smtp_port"])

        def on_progress(current: int, total: int, recipient: str, status: str) -> None:
            self.after(0, lambda: self._handle_progress(current, total, recipient, status))

        sent, failed = send_bulk_emails(
            smtp_host=smtp_host,
            smtp_port=smtp_port,
            sender=sender,
            app_password=app_password,
            recipients=pending,
            subject=subject,
            body_plain=body_plain,
            body_html=body_html,
            cc=cc,
            bcc=bcc,
            attachments=attachments,
            inline_images=inline_images or None,
            on_progress=on_progress,
            should_stop=lambda: self._stop_requested,
            smtp_username=settings["smtp_username"],
            encryption=settings["encryption"],
            from_name=settings["from_name"],
            reply_to=settings["reply_to"],
            verify_ssl=settings["verify_ssl"],
            provider=settings["provider"],
            delay_seconds=wait_seconds,
        )

        self.after(0, lambda: self._finish_sending(sent, failed))

    def _handle_progress(self, current: int, total: int, recipient: str, status: str) -> None:
        if self._closing:
            return
        try:
            progress_value = current / total if total else 0
            self.progress.set(progress_value)
        except tk.TclError:
            return

        if status == "sent":
            if recipient not in self.sent_recipients:
                self.sent_recipients.append(recipient)
            if recipient in self.failed_recipients:
                self.failed_recipients.remove(recipient)
            self._persist_campaign()
            self._update_recipient_preview()
            self.status_label.configure(
                text=f"Sent {current} of {total}",
                text_color=COLORS["success"],
            )
            self._append_log(f"[{current}/{total}] Sent to {recipient}")
        elif status == "failed":
            if recipient not in self.failed_recipients:
                self.failed_recipients.append(recipient)
            self._persist_campaign()
            self._update_recipient_preview()
            self.status_label.configure(
                text=f"Failed at {current} of {total}",
                text_color=COLORS["danger"],
            )
            self._append_log(f"[{current}/{total}] Failed for {recipient}")
        elif status == "auth_failed":
            self.status_label.configure(text="Authentication failed", text_color=COLORS["danger"])
            self._append_log(
                "Authentication failed. Check the email, SMTP username, and mailbox password."
            )
        elif status == "sending":
            self.status_label.configure(
                text=f"Sending {current} of {total}...",
                text_color=COLORS["muted"],
            )

    def _finish_sending(self, sent: int, failed: int) -> None:
        if self._closing:
            return
        self._sending = False
        self.send_button.configure(state="normal")
        self.stop_button.configure(state="disabled")

        if self._stop_requested:
            summary = f"Stopped. Sent: {sent}, Failed: {failed}"
            color = COLORS["warning"]
        elif failed == 0:
            summary = f"Complete. Sent: {sent}, Failed: {failed}"
            color = COLORS["success"]
        else:
            summary = f"Finished with errors. Sent: {sent}, Failed: {failed}"
            color = COLORS["danger"]

        self.status_label.configure(text=summary, text_color=color)
        self._append_log(summary)
        self._update_recipient_preview()

        if failed == 0 and not self._stop_requested:
            messagebox.showinfo("Delivery Complete", summary)
        elif failed:
            messagebox.showwarning("Delivery Finished", summary)


def main() -> None:
    app = MailSenderApp()
    try:
        app.mainloop()
    finally:
        sys.exit(0)


if __name__ == "__main__":
    main()
