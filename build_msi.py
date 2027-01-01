#!/usr/bin/env python3
"""Build the reusable MailFlow Email MSI from dist/MailFlowEmail.exe."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "MailFlow Email"
EXE_NAME = "MailFlowEmail.exe"
MSI_NAME = "MailFlowEmail.msi"
WXS_PATH = ROOT / "installer" / "MailFlowEmail.wxs"
EXE_PATH = ROOT / "dist" / EXE_NAME
MSI_PATH = ROOT / "dist" / MSI_NAME
WORK_DIR = ROOT / "build" / "msi"


def find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    extra = []
    program_files = [
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
    ]
    for base in program_files:
        extra.extend(
            [
                Path(base) / "WiX Toolset v3.14" / "bin" / f"{name}.exe",
                Path(base) / "WiX Toolset v3.11" / "bin" / f"{name}.exe",
                Path(base) / "WiX Toolset v3.10" / "bin" / f"{name}.exe",
            ]
        )
    for candidate in extra:
        if candidate.exists():
            return str(candidate)
    return None


def run(command: list[str]) -> None:
    print(">", " ".join(command))
    subprocess.check_call(command, cwd=ROOT)


def build_with_wix3(candle: str, light: str) -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    wixobj = WORK_DIR / "MailFlowEmail.wixobj"
    run(
        [
            candle,
            "-nologo",
            "-arch",
            "x64",
            f"-dExePath={EXE_PATH}",
            "-out",
            str(wixobj),
            str(WXS_PATH),
        ]
    )
    run([light, "-nologo", "-out", str(MSI_PATH), str(wixobj)])


def build_with_wixl(wixl: str) -> None:
    MSI_PATH.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            wixl,
            "-a",
            "x64",
            "-D",
            f"ExePath={EXE_PATH}",
            "-o",
            str(MSI_PATH),
            str(WXS_PATH),
        ]
    )


def main() -> int:
    if not EXE_PATH.exists():
        print(f"ERROR: {EXE_PATH} is missing.")
        print("Build the EXE first with BUILD_EXE.bat or python build.py on Windows.")
        return 1
    if not WXS_PATH.exists():
        print(f"ERROR: {WXS_PATH} is missing.")
        return 1

    MSI_PATH.parent.mkdir(parents=True, exist_ok=True)
    candle = find_tool("candle")
    light = find_tool("light")
    wixl = find_tool("wixl")

    print(f"Building {APP_NAME} MSI")
    print(f"EXE: {EXE_PATH}")
    if candle and light:
        build_with_wix3(candle, light)
    elif wixl:
        build_with_wixl(wixl)
    else:
        print("ERROR: WiX was not found.")
        print("Windows: install WiX Toolset 3.14 from https://wixtoolset.org/")
        print("Linux: install msitools so the wixl command is available.")
        return 1

    if not MSI_PATH.exists():
        print("ERROR: MSI build finished without creating the file.")
        return 1

    print()
    print(f"DONE: {MSI_PATH}")
    print("Reuse this MSI to install MailFlow Email. It does not replace MailFlow Domain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
