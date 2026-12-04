"""A tiny read-only IMAP server, just enough to exercise the real imaplib client."""

from __future__ import annotations

import email
import email.policy
import re
import socketserver
import threading


class FakeImapServer:
    def __init__(self, messages: dict[int, bytes], password: str = "secret", uidvalidity: int = 42):
        self.messages = messages  # uid -> raw message
        self.password = password
        self.uidvalidity = uidvalidity
        self.commands: list[str] = []
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def send(self, line: bytes) -> None:
                self.wfile.write(line + b"\r\n")

            def handle(self) -> None:
                self.send(b"* OK IMAP4rev1 fake server ready")
                while True:
                    raw = self.rfile.readline()
                    if not raw:
                        return
                    line = raw.decode().rstrip("\r\n")
                    tag, _, rest = line.partition(" ")
                    outer.commands.append(rest)
                    upper = rest.upper()
                    if upper.startswith("CAPABILITY"):
                        self.send(b"* CAPABILITY IMAP4rev1")
                    elif upper.startswith("LOGIN"):
                        if outer.password not in rest:
                            self.send(f"{tag} NO [AUTHENTICATIONFAILED] bad credentials".encode())
                            continue
                    elif upper.startswith(("EXAMINE", "SELECT")):
                        if "MISSING" in upper:
                            self.send(f"{tag} NO no such mailbox".encode())
                            continue
                        self.send(f"* {len(outer.messages)} EXISTS".encode())
                        self.send(f"* OK [UIDVALIDITY {outer.uidvalidity}] ok".encode())
                    elif upper.startswith("UID SEARCH"):
                        uids = sorted(outer.messages)
                        match = re.search(r"UID (\d+):\*", upper)
                        if match:
                            low = int(match.group(1))
                            # Like real servers, "n:*" always includes the last message.
                            uids = [u for u in uids if u >= low] or uids[-1:]
                        self.send(("* SEARCH " + " ".join(map(str, uids))).encode())
                    elif upper.startswith("UID FETCH"):
                        wanted = [int(u) for u in rest.split()[2].split(",")]
                        headers_only = "HEADER.FIELDS" in upper
                        fields = []
                        if headers_only:
                            fields = re.search(r"HEADER\.FIELDS \(([^)]*)\)", rest).group(1).split()
                        for seq, uid in enumerate(sorted(outer.messages), 1):
                            if uid not in wanted:
                                continue
                            raw_msg = outer.messages[uid]
                            if headers_only:
                                msg = email.message_from_bytes(
                                    raw_msg, policy=email.policy.compat32
                                )
                                body = (
                                    "".join(
                                        f"{name}: {msg[name]}\r\n" for name in fields if msg[name]
                                    ).encode()
                                    + b"\r\n"
                                )
                                label = f"BODY[HEADER.FIELDS ({' '.join(fields)})]"
                            else:
                                body, label = raw_msg, "BODY[]"
                            head = f"* {seq} FETCH (UID {uid} RFC822.SIZE {len(raw_msg)} {label} {{{len(body)}}}"
                            self.wfile.write(head.encode() + b"\r\n" + body + b")\r\n")
                    elif upper.startswith("LOGOUT"):
                        self.send(b"* BYE bye")
                        self.send(f"{tag} OK done".encode())
                        return
                    self.send(f"{tag} OK done".encode())

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> FakeImapServer:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._server.shutdown()
        self._server.server_close()
