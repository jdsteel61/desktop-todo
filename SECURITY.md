# Security Policy

## Security and Privacy Model

`desktop-todo` is a local, single-file Python/Tkinter application using only the Python standard library:

- **No network access or telemetry.** The app never makes outbound connections, phones home, or checks for updates.
- **Plain local JSON storage.** Tasks, done history, and settings are stored unencrypted in `data.json` (or the file pointed to by `TODO_DATA`). Avoid storing secrets or passwords in task titles.
- **Crash-safe atomic writes.** Saves write to a temporary file, flush and `fsync`, and atomically replace the target file. Unreadable files are moved aside rather than overwritten.
- **Minimal Windows integration.**
  - **Single instance:** Uses a `Local\` Win32 mutex and window property keyed by a SHA-256 hash of the normalized data file path (never exposing the raw path in the kernel object name).
  - **Start at login (opt-in):** Only when enabled in settings, writes a quoted `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` value (`desktop-todo`) pointing to `pythonw.exe` and `todo.pyw`. Turning it off removes the value.
- **Environment variable trust:** `TODO_DATA` is treated as a trusted local file path configured by the user.

## Reporting a Vulnerability

If you discover a security or data-safety issue, please report it responsibly rather than posting exploit details in a public issue:

- Use GitHub's **Security Advisories** ("Report a vulnerability") on the repository if enabled, or
- Open a minimal issue without sensitive data asking for a private contact channel.

Please include the Windows version, Python version, and steps to reproduce without attaching your personal `data.json`.
