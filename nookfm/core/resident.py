"""Optional background (resident) mode.

When ``general.background_mode`` is on, the first NookFM process stays alive
after its last window closes and listens on a QLocalServer. Later launches
forward their path to it and exit immediately, so a fresh window opens from
the already-warm resident process instead of paying full startup cost again.

``nookfm --quit`` asks the resident process to exit.
"""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def server_name() -> str:
    """One resident per user session."""
    try:
        ident: object = os.getuid()
    except AttributeError:  # Windows has no os.getuid
        import getpass

        ident = getpass.getuser()
    return f"nookfm-resident-{ident}"


def send_to_resident(message: str, name: Optional[str] = None, timeout_ms: int = 300, ack_ms: int = 1500) -> bool:
    """Deliver a one-shot message to a running resident process.

    Returns False quickly when no resident is listening, so callers can fall
    through to a normal launch.
    """
    socket = QLocalSocket()
    socket.connectToServer(name or server_name())
    if not socket.waitForConnected(timeout_ms):
        socket.abort()
        return False
    socket.write(message.encode("utf-8"))
    delivered = socket.waitForBytesWritten(timeout_ms)
    # A live resident answers "ok". A hung or orphaned one accepts the connection
    # but never replies, and the launch must not silently vanish into it.
    acked = delivered and socket.waitForReadyRead(ack_ms) and bytes(socket.readAll()).startswith(b"ok")
    socket.disconnectFromServer()
    if delivered and not acked:
        QLocalServer.removeServer(name or server_name())
    return bool(acked)


class ResidentServer(QObject):
    """Listens for ``open`` and ``quit`` messages from later launches."""

    open_requested = Signal(str)
    quit_requested = Signal()

    def __init__(self, name: Optional[str] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.name = name or server_name()
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)

    def listen(self) -> bool:
        if not self._server.listen(self.name):
            # Stale socket left by a crashed process: clear it and retry once.
            QLocalServer.removeServer(self.name)
            return self._server.listen(self.name)
        return True

    def close(self) -> None:
        self._server.close()

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            # The client writes its whole message immediately, so a short wait
            # here never stalls the UI in practice.
            if socket.waitForReadyRead(1000):
                self._handle(bytes(socket.readAll()).decode("utf-8", "replace"))
                socket.write(b"ok")
                socket.waitForBytesWritten(300)
            socket.disconnectFromServer()
            socket.deleteLater()

    def _handle(self, message: str) -> None:
        command, _, arg = message.partition("\n")
        command = command.strip()
        if command == "open":
            self.open_requested.emit(arg.strip())
        elif command == "quit":
            self.quit_requested.emit()
