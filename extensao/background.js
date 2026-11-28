const SERVER = "http://127.0.0.1:47231";

function allowed(url) {
  const { protocol, hostname } = new URL(url);
  return protocol === "https:" && (hostname === "udemy.com" || hostname.endsWith(".udemy.com") || hostname.endsWith(".udemycdn.com"));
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
    const response = await fetch(SERVER + "/status");
    return response.json();
  }
  if (message.type === "speak") {
    const response = await fetch(SERVER + "/speak", {
      method: "POST",
      headers: { "content-type": "application/json" },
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

chrome.action.onClicked.addListener(() => chrome.tabs.create({ url: chrome.runtime.getURL("player.html") }));

chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  handle(message).then(reply, (error) => reply({
    error: String((error && error.message) || error),
    retryAfter: error && error.retryAfter,
  }));
  return true;
});
