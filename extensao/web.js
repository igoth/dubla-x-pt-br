(() => {
  if (window.chrome && chrome.runtime && chrome.runtime.id) return;
  const PREFIX = "dublax:";
  const read = (key) => {
    try {
      return JSON.parse(localStorage.getItem(PREFIX + key));
    } catch (error) {
      return null;
    }
  };
  const stored = (key) => localStorage.getItem(PREFIX + key) !== null;
  const storage = {
    get(wanted, done) {
      const result = {};
      if (wanted === null || wanted === undefined) {
        Object.keys(localStorage).filter((key) => key.startsWith(PREFIX))
          .forEach((key) => { result[key.slice(PREFIX.length)] = read(key.slice(PREFIX.length)); });
      } else if (typeof wanted === "string" || Array.isArray(wanted)) {
        [].concat(wanted).filter(stored).forEach((key) => { result[key] = read(key); });
      } else {
        Object.keys(wanted).forEach((key) => { result[key] = stored(key) ? read(key) : wanted[key]; });
      }
      if (done) setTimeout(() => done(result));
    },
    set(items, done) {
      Object.keys(items).forEach((key) => localStorage.setItem(PREFIX + key, JSON.stringify(items[key])));
      if (done) setTimeout(done);
    },
  };

  async function call(message) {
    if (message.type === "status") return (await fetch("/status")).json();
    if (message.type !== "speak") throw new Error("mensagem desconhecida");
    const response = await fetch("/speak", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(message.request),
    });
    const body = await response.json();
    return response.ok ? body : { error: body.error || "HTTP " + response.status, retryAfter: body.retry_after };
  }

  window.DUBLA_X_WEB = true;
  window.chrome = {
    runtime: {
      sendMessage(message, reply) {
        call(message).then(reply, (error) => reply({ error: String((error && error.message) || error) }));
      },
    },
    storage: { local: storage },
  };
})();
