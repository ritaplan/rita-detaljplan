"""Kanalen som bryggorna i Claude-appen (``mcp/index.js``) och ChatGPT-appen (``mcp/bridge.py``) når planen genom.

En lokal kanal (``QLocalServer``: named pipe i Windows, annars en socketfil) och inte en nätverksport: den går bara att nå
från den egna datorn och av samma användare, och en webbsida kan inte ansluta till den. Den finns bara medan panelen är
öppen. En anslutning är antingen ett verktygsanrop, en rad JSON in och en rad ut, eller en hälsning (``hello``) som hålls öppen
så länge appen är igång. Anropen körs ett i taget."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import deque
from pathlib import Path
from typing import Callable

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QDir, QObject, QTimer, pyqtSignal
from qgis.PyQt.QtNetwork import QLocalServer, QLocalSocket

from .ai_tools import PlanTools, ToolError
from .mcp_bundle import fingerprint

CLAUDE, CHATGPT = "Claude", "ChatGPT"
SETTLE_MS = 30  # reglerna rättar det som ritats i nästa varv av händelseslingan
MAX_REQUEST = 1_000_000  # byte


def channel_name() -> str:
    """Samma namn som bryggan räknar ut ur användarens hemmapp: ett per användare på datorn."""
    return "rita-detaljplan-" + hashlib.sha256(str(Path.home()).lower().encode("utf-8")).hexdigest()[:16]


def _client(request: dict) -> str:
    name = str(request.get("client") or "AI-appen")[:60]
    for word, app in (("claude", CLAUDE), ("local-agent-mode", CLAUDE), ("codex", CHATGPT), ("chatgpt", CHATGPT), ("openai", CHATGPT)):
        if word in name.lower():
            return app
    return name


def address(name: str = "") -> str:
    """Kanalens adress för ett program utanför QGIS, så som ``QLocalServer`` lägger den."""
    name = name or channel_name()
    return rf"\\.\pipe\{name}" if sys.platform == "win32" else f"{QDir.tempPath()}/{name}"


class ToolServer(QObject):
    present = pyqtSignal(str, bool)  # apparna som är igång, "Claude, ChatGPT", och om något tillägg har en annan version
    starting = pyqtSignal()  # strax innan ett verktyg körs
    done = pyqtSignal(str, str, bool, bool)  # appens namn, verktyget, om det misslyckades, om tillägget har en annan version

    def __init__(self, tools: PlanTools, name: str = "", parent=None):
        super().__init__(parent)
        self._tools, self._name = tools, name or channel_name()
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # bara samma användare
        self._server.newConnection.connect(self._accept)
        self._waiting: deque = deque()
        self._running = False
        # Öppna anslutningar. Utan dem hålls en anslutning bara vid liv av sin egen signal. Städar Python innan appen har hunnit
        # skriva kopplas signalen bort, och appen får aldrig något svar.
        self._sockets: set = set()
        self._present: dict = {}  # öppna hälsningar: appens namn och om tillägget har en annan version
        self._builds = {fingerprint("index.js"), fingerprint("bridge.py")}

    @property
    def address(self) -> str:
        return address(self._name)

    @property
    def listening(self) -> bool:
        return self._server.isListening()

    def open(self) -> str:
        """Öppnar kanalen. Returnerar en förklaring om det inte gick, annars en tom text."""
        if self.listening:
            return ""
        probe = QLocalSocket()
        probe.connectToServer(self._name)
        if probe.waitForConnected(200):
            probe.abort()
            return "AI-assistenten är redan öppen i ett annat QGIS-fönster. Stäng den där först."
        QLocalServer.removeServer(self._name)  # en fil som blivit kvar efter en krasch (inte i Windows)
        return "" if self._server.listen(self._name) else f"Kopplingen kunde inte öppnas: {self._server.errorString()}"

    def close(self) -> None:
        self._server.close()
        while self._waiting:
            self._waiting.popleft()[0].abort()
        for socket in list(self._present):
            socket.abort()
        self._present.clear()

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            buffer = bytearray()
            self._sockets.add(socket)
            socket.disconnected.connect(lambda s=socket: self._gone(s))
            socket.disconnected.connect(socket.deleteLater)
            socket.readyRead.connect(lambda s=socket, b=buffer: self._read(s, b))
            self._read(socket, buffer)

    def _gone(self, socket: QLocalSocket) -> None:
        if not sip.isdeleted(self):
            self._sockets.discard(socket)

    def _read(self, socket: QLocalSocket, buffer: bytearray) -> None:
        buffer += bytes(socket.readAll())
        if len(buffer) > MAX_REQUEST:
            socket.abort()
            return
        line, found, _ = bytes(buffer).partition(b"\n")
        if not found:
            return
        buffer.clear()
        try:
            request = json.loads(line)
            if request.get("hello") is True:
                self._greet(socket, request)
                return
            tool, data = str(request["tool"]), request.get("arguments")
        except (ValueError, KeyError, TypeError, AttributeError):
            socket.abort()
            return
        self._waiting.append((socket, request, tool, data))
        self._next()

    def _greet(self, socket: QLocalSocket, request: dict) -> None:
        self._present[socket] = (_client(request), request.get("build") not in self._builds)
        socket.disconnected.connect(lambda: self._left(socket))
        self._tell_present()

    def _tell_present(self) -> None:
        clients = dict.fromkeys(client for client, _ in self._present.values())  # utan dubbletter, i ordning
        self.present.emit(", ".join(clients), any(other for _, other in self._present.values()))

    def _left(self, socket: QLocalSocket) -> None:
        if sip.isdeleted(self) or self._present.pop(socket, None) is None:
            return
        self._tell_present()

    def _next(self) -> None:
        if self._running or not self._waiting:
            return
        socket, request, tool, data = self._waiting.popleft()
        if socket.state() != QLocalSocket.LocalSocketState.ConnectedState:  # appen väntar inte längre på svaret
            self._next()
            return
        self._running = True
        self.starting.emit()
        listening = self._tools.listening()
        listening.__enter__()
        started: dict = {}

        def attempt(action: Callable[[], str]) -> tuple[str, bool]:
            try:
                return action(), False
            except ToolError as exc:
                return str(exc), True
            except Exception as exc:  # noqa: BLE001 - ett fel i pluginet ska bli ett svar, inte en app som väntar
                return f"Oväntat fel i pluginet: {exc}", True

        def start() -> str:
            started["finish"] = self._tools.start(tool, data)
            return ""

        text, failed = attempt(start)

        def settle() -> None:
            nonlocal text, failed
            if sip.isdeleted(self):  # pluginet stängdes av under tiden
                listening.__exit__(None, None, None)
                return
            try:
                if not failed:
                    text, failed = attempt(started["finish"])
            finally:
                listening.__exit__(None, None, None)
                self._running = False
            if socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
                image = {} if failed or not self._tools.image else {"image": self._tools.image}
                socket.write((json.dumps({"text": text, "error": failed, **image}, ensure_ascii=False) + "\n").encode("utf-8"))
                socket.flush()
            self.done.emit(_client(request), tool, failed, request.get("build") not in self._builds)
            self._next()

        QTimer.singleShot(SETTLE_MS, settle)
