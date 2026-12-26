"""Samtalet med AI-tjänsten (prototyp): skickar det användaren skriver, kör verktygen den ber om och skickar tillbaka
resultatet, tills den svarar med vanlig text.

Anropen går genom QGIS egen nätverkshantering, så att kommunens proxy och certifikat gäller, och utan att låsa QGIS. Därför
används inte Anthropics Python-paket: ett plugin kan inte installera paket i QGIS. Svaret strömmas, annars avbryter QGIS
nätverkshantering ett svar som dröjer mer än en minut."""
from __future__ import annotations

import json
from typing import Callable, Optional
from urllib.parse import urlparse

from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsNetworkAccessManager
from qgis.PyQt.QtCore import QByteArray, QObject, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from .ai_tools import SYSTEM, TOOLS, PlanTools, ToolError

URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
MODEL = "claude-opus-5-6"
MAX_TOKENS = 32000
MAX_ROUNDS = 40  # så många gånger får AI:n använda verktyg på en fråga, innan användaren får ta ställning
SETTLE_MS = 30  # reglerna rättar det som ritats i nästa varv av händelseslingan

ACTIVITY = {"las_planen": "Läser planen", "sok_bestammelse": "Söker i planbestämmelsekatalogen", "rita": "Ritar",
            "rita_indragen": "Ritar", "fyll_resten": "Fyller resten", "tilldela": "Tilldelar bestämmelse",
            "ta_bort": "Tar bort", "kontrollera": "Kontrollerar planen"}
STOPPED = "Avbrutet. Det som redan ritats ligger kvar och kan ångras."


class AiError(RuntimeError):
    """Något gick fel mot tjänsten. Texten är avsedd för användaren."""


def read_key(authcfg: str) -> str:
    """API-nyckeln ur QGIS autentiseringsdatabas (lösenordet i en konfiguration av typen Grundläggande autentisering)."""
    if not authcfg:
        return ""
    config = QgsAuthMethodConfig()
    QgsApplication.authManager().loadAuthenticationConfig(authcfg, config, True)
    return config.config("password").strip()


def parse_stream(data: bytes) -> dict:
    """Sätter ihop ett strömmat svar till ett meddelande. Blocken ska skickas tillbaka oförändrade i nästa fråga."""
    message: dict = {"content": [], "stop_reason": None, "usage": {}}
    partial: dict[int, str] = {}
    for line in data.decode("utf-8", "replace").splitlines():
        if not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:])
        except json.JSONDecodeError:
            raise AiError("Svaret från AI-tjänsten gick inte att läsa.") from None
        kind = event.get("type")
        if kind == "error":
            raise AiError(f"AI-tjänsten avbröt svaret: {(event.get('error') or {}).get('message', '')}")
        if kind == "message_start":
            message["usage"].update(event["message"].get("usage") or {})
        elif kind == "content_block_start":
            message["content"].append(dict(event["content_block"]))
        elif kind == "content_block_delta":
            block, delta = message["content"][event["index"]], event["delta"]
            for name, field in (("text_delta", "text"), ("thinking_delta", "thinking"), ("signature_delta", "signature")):
                if delta["type"] == name:
                    block[field] = block.get(field, "") + delta[field]
            if delta["type"] == "input_json_delta":
                partial[event["index"]] = partial.get(event["index"], "") + delta["partial_json"]
        elif kind == "message_delta":
            message["stop_reason"] = event["delta"].get("stop_reason") or message["stop_reason"]
            message["usage"].update(event.get("usage") or {})
        elif kind == "message_stop":
            message["complete"] = True
    if not message.pop("complete", False):
        raise AiError("Svaret från AI-tjänsten bröts innan det var klart.")
    if message["stop_reason"] == "tool_use":
        for index, text in partial.items():
            try:
                message["content"][index]["input"] = json.loads(text) if text.strip() else {}
            except json.JSONDecodeError:
                raise AiError("AI-tjänsten gav en ofullständig ritinstruktion. Inget av den utfördes.") from None
    return message


def explain(status: Optional[int], body: bytes, fallback: str) -> str:
    try:
        detail = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = fallback
    known = {401: "AI-tjänsten godtar inte nyckeln.", 403: "Nyckeln saknar behörighet.",
             429: "Gränsen för hur mycket nyckeln får användas är nådd. Vänta en stund.",
             529: "AI-tjänsten är överbelastad just nu. Försök igen om en stund."}
    if status is None:
        return f"Fick ingen kontakt med AI-tjänsten: {detail}"
    return f"{known.get(status, f'AI-tjänsten svarade med fel {status}.')} ({detail})"


class Conversation(QObject):
    said = pyqtSignal(str)  # text från AI:n
    working = pyqtSignal(str)  # vad som pågår just nu
    ended = pyqtSignal(str)  # frågan är klar; texten är tom eller förklarar varför den avbröts

    def __init__(self, tools: PlanTools, key: Callable[[], str], url: str = URL, parent=None):
        super().__init__(parent)
        parsed = urlparse(url)
        if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("Adressen måste börja med https://.")
        self._tools, self._key, self._url = tools, key, url
        self.messages: list[dict] = []
        self.usage = {"in": 0, "cached": 0, "out": 0}
        self._reply: Optional[QNetworkReply] = None
        self._rounds = 0
        self._length = 0  # samtalets längd före frågan, om den måste tas tillbaka
        self._run = 0  # ökar när en fråga börjar eller stoppas: fördröjda steg från en tidigare fråga ska inte köras
        self.busy = False

    def ask(self, text: str) -> None:
        if self.busy:
            return
        self._length, self._rounds = len(self.messages), 0
        self._run += 1
        self.messages.append({"role": "user", "content": text})
        self.busy = True
        self._send()

    def stop(self) -> None:
        if not self.busy:
            return
        self._run += 1
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.abort()
            reply.deleteLater()
        self._finish(STOPPED)

    def _finish(self, problem: str = "") -> None:
        if problem:  # en halv fråga kan inte fortsättas: tjänsten kräver svar på varje verktyg den bett om
            del self.messages[self._length:]
        self.busy = False
        self.ended.emit(problem)

    def body(self) -> dict:
        return {"model": MODEL, "max_tokens": MAX_TOKENS, "stream": True, "system": SYSTEM, "tools": TOOLS,
                "output_config": {"effort": "medium"}, "cache_control": {"type": "ephemeral"}, "messages": self.messages}

    def _send(self) -> None:
        key = self._key()
        if not key:
            self._finish("Ingen API-nyckel är vald.")
            return
        self.working.emit("Tänker")
        request = QNetworkRequest(QUrl(self._url))
        for name, value in (("content-type", "application/json"), ("x-api-key", key), ("anthropic-version", API_VERSION)):
            request.setRawHeader(name.encode(), value.encode())
        # nyckeln får inte följa med till en annan adress
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        reply = QgsNetworkAccessManager.instance().post(request, QByteArray(json.dumps(self.body()).encode()))
        self._reply = reply
        reply.finished.connect(lambda: self._received(reply))

    def _received(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:  # stoppad
            return
        self._reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        data, error = bytes(reply.readAll()), reply.errorString()
        reply.deleteLater()
        try:
            if status != 200:
                raise AiError(explain(status, data, error))
            message = parse_stream(data)
        except AiError as exc:
            self._finish(str(exc))
            return
        used = message["usage"]
        self.usage["cached"] += used.get("cache_read_input_tokens") or 0
        self.usage["in"] += (used.get("input_tokens") or 0) + (used.get("cache_creation_input_tokens") or 0)
        self.usage["out"] += used.get("output_tokens") or 0
        self._handle(message)

    def _handle(self, message: dict) -> None:
        reason = message["stop_reason"]
        if reason not in ("tool_use", "end_turn"):
            self._finish({"max_tokens": "Svaret blev för långt och bröts. Dela upp uppgiften.",
                          "refusal": "AI-tjänsten avböjde frågan."}.get(reason, f"Svaret bröts ({reason})."))
            return
        self.messages.append({"role": "assistant", "content": message["content"]})
        for block in message["content"]:
            if block["type"] == "text" and block["text"].strip():
                self.said.emit(block["text"].strip())
        if reason == "end_turn":
            self._finish()
            return
        self._rounds += 1
        if self._rounds > MAX_ROUNDS:
            self._finish("Uppgiften tog för många steg. Titta på det som ritats och dela upp resten.")
            return
        self._run_tools([b for b in message["content"] if b["type"] == "tool_use"], [], self._run)

    def _run_tools(self, waiting: list, results: list, run: int) -> None:
        """Kör verktygen ett i taget. Mellan varje får händelseslingan gå, så att reglerna hinner rätta ytan och kartan ritas om."""
        if run != self._run:
            return
        if not waiting:
            self.messages.append({"role": "user", "content": results})
            self._send()
            return
        block, rest = waiting[0], waiting[1:]
        self.working.emit(ACTIVITY.get(block["name"], "Arbetar"))
        listening = self._tools.listening()
        listening.__enter__()

        def done(action: Callable[[], str]):
            result = {"type": "tool_result", "tool_use_id": block["id"]}
            try:
                result["content"] = action()
            except ToolError as exc:
                result.update(content=str(exc), is_error=True)
            except Exception as exc:  # noqa: BLE001 - ett fel i pluginet ska inte lämna chatten hängande
                result.update(content=f"Oväntat fel i pluginet: {exc}", is_error=True)
            return result

        started: dict = {}
        first = done(lambda: started.setdefault("finish", self._tools.start(block["name"], block["input"])) and "")

        def settle():
            try:
                results.append(first if first.get("is_error") else done(started["finish"]))
            finally:
                listening.__exit__(None, None, None)
            self._run_tools(rest, results, run)

        QTimer.singleShot(SETTLE_MS, settle)
