"""Bryggan mellan ChatGPT-appen och Rita Detaljplan i QGIS. Gör samma sak som ``index.js`` gör för Claude-appen.

ChatGPT-appen startar programmet med den Python som följer med QGIS och pratar MCP med det (en JSON-rad per meddelande på
stdin och stdout). Varje verktygsanrop skickas vidare till QGIS genom en lokal kanal (named pipe i Windows, annars en
socketfil) som bara finns medan panelen AI-assistent är öppen. Inget nätverk och inga paket: bara Pythons standardbibliotek,
eftersom filen körs utanför QGIS. Kanalens adress ges som argument."""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
TIMEOUT, RETRY, BUSY = 55, 2, 231  # sekunder, och Windows felkod när alla platser i kanalen är upptagna
CLOSED = ("Fick ingen kontakt med Rita Detaljplan. Be användaren öppna planen i QGIS och klicka på knappen AI-assistent "
          "i pluginets verktygsfält. Kopplingen är bara öppen medan den panelen är öppen.")
SLOW = "QGIS svarade inte i tid. Läs planen igen innan du fortsätter: ändringen kan ha gjorts."
CUT = "QGIS stängde kopplingen innan svaret var klart. Läs planen igen innan du fortsätter."


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def connect(channel: str):
    """Öppnar kanalen som en fil att läsa och skriva i. ``OSError`` när panelen är stängd."""
    if sys.platform != "win32":
        link = socket.socket(socket.AF_UNIX)
        try:
            link.connect(channel)
            return link.makefile("rwb", buffering=0)
        finally:
            link.close()  # filen håller anslutningen öppen
    for _ in range(20):
        try:
            return open(channel, "r+b", buffering=0)
        except OSError as exc:
            if getattr(exc, "winerror", None) != BUSY:
                raise
            time.sleep(0.1)
    raise OSError("Kanalen är upptagen.")


class Bridge:
    def __init__(self, channel: str, listing: dict, output):
        self.channel, self.listing, self.output = channel, listing, output
        self.client = "AI-appen"
        self.lock = threading.Lock()
        self.announced = False

    def write(self, message: dict) -> None:
        with self.lock:
            self.output.write(json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode("utf-8") + b"\n")
            self.output.flush()

    def send(self, link, message: dict) -> None:
        link.write(json.dumps({"build": self.listing["build"], "client": self.client, **message}).encode("ascii") + b"\n")

    def announce(self) -> None:
        """En anslutning som bara säger att appen är igång, så att panelen i QGIS kan visa det. Görs om tills panelen öppnas."""
        while True:
            try:
                with connect(self.channel) as link:
                    self.send(link, {"hello": True})
                    while link.read(1024):
                        pass
            except OSError:
                pass
            time.sleep(RETRY)

    def call(self, tool: str, arguments: dict) -> dict:
        answer: list = []

        def ask() -> None:
            try:
                link = connect(self.channel)
            except OSError:
                answer.append((CLOSED, True, None))
                return
            data = b""
            try:
                with link:
                    self.send(link, {"tool": tool, "arguments": arguments})
                    while b"\n" not in data:
                        part = link.read(65536)
                        if not part:
                            break
                        data += part
                reply = json.loads(data)
                answer.append((str(reply["text"]), bool(reply["error"]), reply.get("image")))
            except (OSError, ValueError, KeyError, TypeError):
                answer.append((CUT, True, None))

        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        asking.join(TIMEOUT)
        text, failed, image = answer[0] if answer else (SLOW, True, None)
        picture = [{"type": "image", "data": image["data"], "mimeType": image["mimeType"]}] if image else []
        return {"content": [{"type": "text", "text": text}, *picture], "isError": failed}

    def handle(self, method: str, params: dict) -> dict:
        if method == "initialize":
            info = params.get("clientInfo") or {}
            self.client = str(info.get("title") or info.get("name") or self.client)[:60]
            wanted = params.get("protocolVersion")
            return {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
                    "serverInfo": {"name": "rita-detaljplan", "title": "Rita Detaljplan", "version": self.listing["version"]},
                    "instructions": self.listing["instructions"]}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.listing["tools"]}
        if method == "tools/call":
            if params.get("name") not in [tool["name"] for tool in self.listing["tools"]]:
                raise RpcError(-32602, f"Okänt verktyg: {params.get('name')}")
            return self.call(params["name"], params.get("arguments") or {})
        raise RpcError(-32601, f"Metoden finns inte: {method}")

    def answer(self, message: dict) -> None:
        params = message.get("params")
        try:
            self.write({"id": message["id"], "result": self.handle(message["method"], params if isinstance(params, dict) else {})})
        except RpcError as exc:
            self.write({"id": message["id"], "error": {"code": exc.code, "message": str(exc)}})
            return
        if not self.announced:
            self.announced = True  # först nu är appens namn känt
            threading.Thread(target=self.announce, daemon=True).start()

    def run(self, lines) -> None:
        for line in lines:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError:
                self.write({"id": None, "error": {"code": -32700, "message": "Ogiltig JSON"}})
                continue
            if not isinstance(message, dict) or message.get("id") is None or not isinstance(message.get("method"), str):
                continue  # en avisering, eller ett svar
            if message["method"] == "tools/call":  # ett långsamt verktyg ska inte hindra andra frågor
                threading.Thread(target=self.answer, args=(message,), daemon=True).start()
            else:
                self.answer(message)


if __name__ == "__main__":
    tools = json.loads(Path(__file__).with_name("tools.json").read_text(encoding="utf-8"))
    try:
        Bridge(sys.argv[1], tools, sys.stdout.buffer).run(sys.stdin.buffer)
    finally:
        os._exit(0)  # appen har stängts: vänta inte på trådarna
