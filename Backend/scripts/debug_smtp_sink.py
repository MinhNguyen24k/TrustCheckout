"""Debug SMTP sink — dev only, never for production.

A minimal stdlib-only SMTP server (Python 3.12 removed
``python -m smtpd``) that accepts every message, prints it to
stdout and appends the raw message to ``--out``. It implements
just enough SMTP for ``smtplib``: EHLO/HELO, MAIL FROM, RCPT TO,
DATA, RSET, NOOP, QUIT. No authentication, no TLS, no delivery —
nothing ever leaves this machine.

Usage:
    python Backend/scripts/debug_smtp_sink.py --port 1025 --out /tmp/tc-mail.log

Then run the API with email pointed at it:
    EMAIL_ENABLED=true SMTP_HOST=127.0.0.1 SMTP_PORT=1025 \\
      SMTP_FROM=noreply@trustcheckout.test \\
      FRONTEND_BASE_URL=http://localhost:5173 \\
      .venv/bin/uvicorn app.main:app --port 8000

Registering then shows the verification email (with the real
``/verify-email?token=...`` link) in this sink's output.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime


async def handle_client(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, out_path: str
) -> None:
    peer = writer.get_extra_info("peername")
    writer.write(b"220 trustcheckout-debug-sink ready\r\n")
    await writer.drain()
    mail_from = ""
    rcpt_tos: list[str] = []
    data_lines: list[str] = []
    in_data = False
    try:
        while True:
            raw = await reader.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if in_data:
                if line == ".":
                    in_data = False
                    body = "\n".join(data_lines)
                    stamp = datetime.now(UTC).isoformat()
                    record = (
                        f"\n===== {stamp} from={mail_from} to={','.join(rcpt_tos)} "
                        f"({peer}) =====\n{body}\n"
                    )
                    print(record, flush=True)
                    with open(out_path, "a", encoding="utf-8") as fh:
                        fh.write(record)
                    data_lines = []
                    writer.write(b"250 OK: message accepted\r\n")
                    await writer.drain()
                else:
                    data_lines.append(line[1:] if line.startswith("..") else line)
                continue
            upper = line.upper()
            if upper.startswith("EHLO") or upper.startswith("HELO"):
                writer.write(b"250-trustcheckout-debug-sink\r\n250 8BITMIME\r\n")
            elif upper.startswith("MAIL FROM:"):
                mail_from = line.split(":", 1)[1].strip()
                rcpt_tos = []
                writer.write(b"250 OK\r\n")
            elif upper.startswith("RCPT TO:"):
                rcpt_tos.append(line.split(":", 1)[1].strip())
                writer.write(b"250 OK\r\n")
            elif upper == "DATA":
                in_data = True
                writer.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif upper in {"RSET", "NOOP"}:
                writer.write(b"250 OK\r\n")
            elif upper == "QUIT":
                writer.write(b"221 Bye\r\n")
                await writer.drain()
                break
            elif upper.startswith("VRFY"):
                writer.write(b"252 Cannot VRFY user\r\n")
            else:
                writer.write(b"500 Command not recognized\r\n")
            await writer.drain()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1025)
    parser.add_argument("--out", default="/tmp/tc-mail.log")
    args = parser.parse_args()
    server = await asyncio.start_server(
        lambda r, w: handle_client(r, w, args.out), args.host, args.port
    )
    print(
        f"Debug SMTP sink listening on {args.host}:{args.port}, appending mail to {args.out}",
        flush=True,
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
