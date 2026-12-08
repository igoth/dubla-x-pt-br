const LOCAL = "http://127.0.0.1:47231";
const api = globalThis.browser || chrome;

function allowed(url) {
  const { protocol, hostname } = new URL(url);
  return protocol === "https:" && (hostname === "udemy.com" || hostname.endsWith(".udemy.com") || hostname.endsWith(".udemycdn.com"));
}

async function server() {
  const { servidor, chave } = await api.storage.local.get({ servidor: "", chave: "" });
  return { base: servidor || LOCAL, headers: chave ? { "x-dubla-x-chave": chave } : {} };
}

async function handle(message) {
  if (message.type === "fetch") {
    if (!allowed(message.url)) throw new Error("endereço não permitido");
    const response = await fetch(message.url, {
      credentials: "include",
      headers: { accept: message.as === "json" ? "application/json, text/plain, */*" : "text/vtt, text/plain, */*" },
    });
    if (!response.ok) throw new Error("HTTP " + response.status + " em " + new URL(message.url).pathname);
    return { data: message.as === "json" ? await response.json() : await response.text() };
  }
  if (message.type === "status") {
    const { base, headers } = await server();
    const response = await fetch(base + "/status", { headers: headers });
    return response.json();
  }
  if (message.type === "speak") {
    const { base, headers } = await server();
    const response = await fetch(base + "/speak", {
      method: "POST",
      headers: Object.assign({ "content-type": "application/json" }, headers),
      body: JSON.stringify(message.request),
    });
    const body = await response.json();
    if (!response.ok) {
      throw Object.assign(new Error(body.error || "HTTP " + response.status), { retryAfter: body.retry_after });
    }
    return body;
  }
  throw new Error("mensagem desconhecida");
}

chrome.action.onClicked.addListener(async () => {
  const { servidor } = await api.storage.local.get({ servidor: "" });
  chrome.tabs.create({ url: servidor ? servidor + "/" : chrome.runtime.getURL("player.html") });
});

chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  handle(message).then(reply, (error) => reply({
    error: String((error && error.message) || error),
    retryAfter: error && error.retryAfter,
  }));
  return true;
});
