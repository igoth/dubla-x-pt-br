(() => {
  const box = document.getElementById("dubla-x-parear");
  const home = /^(10|127)\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\./.test(location.hostname) || location.hostname.endsWith(".local");
  if (!box || !home || location.protocol !== "http:" || !box.dataset.chave) return;
  const api = globalThis.browser || chrome;
  api.storage.local.set({ servidor: location.origin, chave: box.dataset.chave }).then(() => {
    box.textContent = "Pronto: a extensão está conectada a este PC. Agora abra uma aula da Udemy ou da APIsec e ligue a dublagem.";
    box.className = "ok";
  });
})();
