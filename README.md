# MailFlow Email

Send emails one by one to addresses stored in an Excel (`.xlsx`) file. This app is only for **personal mailboxes**: Gmail, Google Workspace, Outlook, and Yahoo.

For Hostinger, cPanel, Plesk, DirectAdmin, and other domain panels, use the separate **MailFlow Domain** app in `/home/dev/WorkSpace/mailautomation-domain`. Both apps can run at the same time.

Multiple emails in a single cell (comma-separated) are treated as separate recipients.

## Requirements

- Python 3.9+ (64-bit recommended on Windows)
- **Linux GUI:** install Tkinter first: `sudo apt install python3-tk`
- **Windows:** Tkinter is included with the standard Python installer from [python.org](https://www.python.org/downloads/)
- Gmail, Google Workspace, Outlook, or Yahoo
- For Gmail: use an [App Password](https://support.google.com/accounts/answer/185833), not your normal login password
- Domain mailboxes belong in the separate MailFlow Domain app

## Excel format

- First row must be column headers
- Choose the column that contains email addresses
- Data starts from row 2
- One email per cell, or multiple comma-separated emails in one cell

Example:

| Name  | Email                         |
|-------|-------------------------------|
| Alice | alice@example.com             |
| Bob   | bob@example.com, bob2@mail.com |

---

## GUI App (recommended)

Professional desktop interface with sidebar navigation, HTML editor, session save/load, and send progress tracking.

**Linux GUI (this PC):**
```bash
cd /home/dev/WorkSpace/mailautomation
sudo apt install python3-tk
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python mail_sender_gui.py
```

The window title is **MailFlow Email — Gmail, Outlook, Yahoo**. Domain campaigns use the other app:

```bash
cd /home/dev/WorkSpace/mailautomation-domain
source .venv/bin/activate
python mail_sender_gui.py
```

**Windows GUI:**
```powershell
cd C:\path\to\mailautomation
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python mail_sender_gui.py
```

### GUI features

- Mailbox connection for Gmail and hosted domain email (Hostinger, cPanel, Plesk, DirectAdmin, custom SMTP)
- Provider presets that fill SMTP host, port, and encryption
- **How to get these settings** opens a guide for the selected mailbox type
- Test Connection button before a campaign starts
- Optional From name and Reply-To
- Wait between emails, in seconds
- Excel file browser with column selector
- HTML email editor (Visual / HTML Source / Preview)
- Save button on every section + auto-load on startup
- Sent / pending / failed tracking (no duplicate sends after restart)
- Progress bar, live log, and stop button

### Run GUI executable

**Linux / macOS:**
```bash
./dist/MailFlowEmail
```

**Windows:**
```powershell
dist\MailFlowEmail.exe
```

**Windows MSI (reusable installer):**
```powershell
msiexec /i MailFlowEmail.msi
```

---

## Build executables with PyInstaller

### Windows (recommended)

1. Install **Python 3.9+** from [python.org](https://www.python.org/downloads/)
2. During install, check **"Add python.exe to PATH"**
3. Copy the project folder to your PC (e.g. `C:\mailautomation`)
4. Open **Command Prompt** or **PowerShell** in that folder
5. Run:

```bat
BUILD_EXE.bat
BUILD_MSI.bat
```

`BUILD_MSI.bat` needs [WiX Toolset 3.14](https://github.com/wixtoolset/wix3/releases).

Or step by step:

```powershell
cd C:\path\to\mailautomation
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python build.py
```

**Output:**
```text
dist\mail-sender.exe       # CLI
dist\MailFlowEmail.exe     # GUI (no console window)
dist\MailFlowEmail.msi     # reusable Windows installer
```

**Session data on Windows** (saved settings + send progress):
```text
C:\Users\<YourName>\.mailflow-pro\session.json
```

### Linux / macOS

```bash
chmod +x build.sh
./build.sh
```

Or:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python build.py
```

**Output:**
```text
dist/mail-sender       # CLI
dist/MailFlowEmail     # GUI
```

### Build files

| File | Purpose |
|------|---------|
| `BUILD_EXE.bat` | Reusable Windows EXE build |
| `BUILD_MSI.bat` | Reusable Windows MSI build |
| `build.bat` | One-click Windows build |
| `build.sh` | Linux/macOS build |
| `build.py` | Cross-platform build script (used by both) |
| `build_msi.py` | Builds the MSI from the EXE |
| `installer/MailFlowEmail.wxs` | WiX source; keep the UpgradeCode when rebuilding |
| `mail-sender.spec` | PyInstaller config for CLI |
| `mail-sender-gui.spec` | PyInstaller config for GUI |

### PyInstaller options used

| Flag / setting | Purpose |
|----------------|---------|
| `--onefile` | Single `.exe` file on Windows |
| `console=False` | GUI runs without a black terminal window |
| `collect_all(customtkinter)` | Bundles theme assets |
| `collect_all(tkhtmlview)` | Bundles HTML preview support |
| Hidden imports | `mail_core`, `html_editor`, `session_store`, `openpyxl` |

Rebuild from scratch:
```powershell
python build.py
```

---

## CLI Script

```bash
python send_mails.py
```

---

## SMTP settings

Pick the mailbox type in the GUI. The app fills the usual host, port, and encryption. You can still edit them if your panel shows different values.

| Mailbox type | SMTP host | Port | Encryption | Password |
|--------------|-----------|------|------------|----------|
| Gmail | `smtp.gmail.com` | `587` | STARTTLS | Google App Password |
| Google Workspace | `smtp.gmail.com` | `587` | STARTTLS | Google App Password |
| Outlook / Microsoft 365 | `smtp.office365.com` | `587` | STARTTLS | Password or app password |
| Yahoo | `smtp.mail.yahoo.com` | `587` | STARTTLS | Yahoo app password |
| Hostinger (hPanel) | `smtp.hostinger.com` | `465` | SSL | Mailbox password |
| cPanel / domain hosting | `mail.yourdomain.com` | `465` | SSL | Mailbox password |
| Plesk panel | `mail.yourdomain.com` | `587` | STARTTLS | Mailbox password |
| DirectAdmin panel | `mail.yourdomain.com` | `465` | SSL | Mailbox password |
| Any other hosting | Copy from the panel | `465` or `587` | SSL or STARTTLS | Mailbox password |

In the GUI, select a mailbox type or click **How to get these settings**. The guide shows where to find Sender Email, From Name, SMTP Username, password, host, port, and encryption for that panel.

### Hostinger hPanel

1. Open **Emails** and select the domain mailbox.
2. Open the mailbox configuration / connect apps page.
3. In MailFlow Pro choose **Hostinger (hPanel)**.
4. Enter the full email, mailbox password, and leave host as `smtp.hostinger.com`.
5. Click **Test Connection**, then run the campaign.

If port 465 is blocked, switch port to `587` and encryption to **STARTTLS**.

### cPanel

1. Open **Email Accounts**.
2. Next to the mailbox, open **Connect Devices** or **Configure Mail Client**.
3. Copy the outgoing server, usually `mail.yourdomain.com`.
4. In MailFlow Pro choose **cPanel / domain hosting**.
5. Enter the full email and mailbox password. The host is filled as `mail.yourdomain.com`.
6. Click **Test Connection**, then run the campaign.

### Any other panel (Plesk, DirectAdmin, GoDaddy, Namecheap, and similar)

1. Open the email client / SMTP settings in that panel.
2. Choose **Any other hosting / custom SMTP**.
3. Paste SMTP host, port, encryption, username (usually the full email), and mailbox password.
4. Click **Test Connection**, then run the campaign.

Username is the full email address on almost every host.

## Project files

| File | Description |
|------|-------------|
| `mail_sender_gui.py` | Premium GUI application |
| `send_mails.py` | CLI version |
| `mail_core.py` | Shared mail and Excel logic |
| `smtp_settings.py` | Gmail and hosted-domain SMTP presets |
| `html_editor.py` | HTML email editor widget |
| `session_store.py` | Save/load session and campaign progress |
| `sample_recipients.xlsx` | Example Excel file |

## Troubleshooting

**Authentication failed**

- Gmail: use an App Password, not the regular password, and enable 2-Step Verification first
- Hosted domain mail: use the mailbox password from Hostinger, cPanel, or the other panel
- Confirm SMTP username is the full email address
- Click **Test Connection** and match host, port, and encryption to the panel

**Windows: `python` is not recognized**

- Reinstall Python and enable **Add to PATH**, or use `py -3 build.bat`

**Windows: SmartScreen / antivirus blocks the `.exe`**

- Normal for unsigned PyInstaller apps. Click **More info → Run anyway**, or add an exception in your antivirus.

**Windows: GUI opens then closes immediately**

- Rebuild with `python build.py`
- Run from Command Prompt to see errors: `dist\mail-sender-gui.exe`
- For debugging, temporarily set `console=True` in `mail-sender-gui.spec` and rebuild

**GUI does not open after PyInstaller build (Linux)**

- Install Tkinter: `sudo apt install python3-tk`
- Rebuild with `python build.py`

**Excel file error**

- Use `.xlsx` format (not `.xls`)
- Close the file in Excel before running the app

**Session not restoring**

- Click **Save** on each section, or send emails (auto-saves progress)
- Check `%USERPROFILE%\.mailflow-pro\session.json` on Windows
