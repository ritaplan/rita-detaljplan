// Bryggan mellan Claude-appen och Rita Detaljplan i QGIS. Claude-appen startar programmet och pratar MCP med det (en
// JSON-rad per meddelande på stdin och stdout). Varje verktygsanrop skickas vidare till QGIS genom en lokal kanal (named
// pipe i Windows, annars en socketfil) som bara finns medan panelen AI-assistent är öppen. Inget nätverk, inga paket.
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const net = require("net");
const os = require("os");
const path = require("path");
const readline = require("readline");

const { version, build, instructions, tools } = JSON.parse(fs.readFileSync(path.join(__dirname, "tools.json"), "utf8"));
const VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const TIMEOUT_MS = 60000;
const RETRY_MS = 2000;
const CLOSED = "Fick ingen kontakt med Rita Detaljplan. Be användaren öppna planen i QGIS och klicka på knappen AI-assistent " +
  "i pluginets verktygsfält. Kopplingen är bara öppen medan den panelen är öppen.";

const user = crypto.createHash("sha256").update(os.homedir().toLowerCase(), "utf8").digest("hex").slice(0, 16);
const name = `rita-detaljplan-${user}`;
const channel = process.platform === "win32" ? `\\\\.\\pipe\\${name}` : path.join(os.tmpdir(), name);
let client = "AI-appen";

// En anslutning som bara säger att Claude-appen är igång, så att panelen i QGIS kan visa det. Den görs om tills panelen öppnas.
function announce() {
  const socket = net.connect(channel);
  socket.on("connect", () => socket.write(JSON.stringify({ build, client, hello: true }) + "\n"));
  socket.on("error", () => {}); // panelen är stängd: "close" kommer efteråt
  socket.on("close", () => setTimeout(announce, RETRY_MS));
  socket.resume();
}

let announced = false;

function callQgis(tool, args) {
  return new Promise((resolve) => {
    let answer = "";
    let settled = false;
    const finish = (text, isError, image) => {
      if (settled) return;
      settled = true;
      socket.destroy();
      const picture = image ? [{ type: "image", data: image.data, mimeType: image.mimeType }] : [];
      resolve({ content: [{ type: "text", text }, ...picture], isError });
    };
    const socket = net.connect(channel);
    socket.setEncoding("utf8");
    socket.setTimeout(TIMEOUT_MS, () => finish("QGIS svarade inte i tid. Läs planen igen innan du fortsätter: ändringen kan ha gjorts.", true));
    socket.on("connect", () => socket.write(JSON.stringify({ build, client, tool, arguments: args }) + "\n"));
    socket.on("data", (part) => {
      answer += part;
      const end = answer.indexOf("\n");
      if (end < 0) return;
      try {
        const { text, error, image } = JSON.parse(answer.slice(0, end));
        finish(String(text), Boolean(error), image);
      } catch {
        finish("Svaret från QGIS gick inte att läsa.", true);
      }
    });
    socket.on("error", () => finish(CLOSED, true));
    socket.on("close", () => finish("QGIS stängde kopplingen innan svaret var klart. Läs planen igen innan du fortsätter.", true));
  });
}

async function handle({ method, params = {} }) {
  switch (method) {
    case "initialize":
      client = String(params.clientInfo?.title || params.clientInfo?.name || client).slice(0, 60);
      return {
        protocolVersion: VERSIONS.includes(params.protocolVersion) ? params.protocolVersion : VERSIONS[0],
        capabilities: { tools: {} },
        serverInfo: { name: "rita-detaljplan", title: "Rita Detaljplan", version },
        instructions,
      };
    case "ping":
      return {};
    case "tools/list":
      return { tools };
    case "tools/call":
      if (!tools.some((tool) => tool.name === params.name)) throw { code: -32602, message: `Okänt verktyg: ${params.name}` };
      return callQgis(params.name, params.arguments ?? {});
    default:
      throw { code: -32601, message: `Metoden finns inte: ${method}` };
  }
}

const write = (message) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...message }) + "\n");

readline.createInterface({ input: process.stdin }).on("line", async (line) => {
  if (!line.trim()) return;
  let message;
  try {
    message = JSON.parse(line);
  } catch {
    write({ id: null, error: { code: -32700, message: "Ogiltig JSON" } });
    return;
  }
  if (message?.id === undefined || typeof message.method !== "string") return; // en avisering, eller ett svar
  try {
    write({ id: message.id, result: await handle(message) });
    if (!announced) {
      announced = true;
      announce(); // först nu är appens namn känt
    }
  } catch (error) {
    write({ id: message.id, error: { code: error.code ?? -32603, message: String(error.message ?? error) } });
  }
}).on("close", () => process.exit(0));
