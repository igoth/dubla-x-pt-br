(() => {
  const dubbing = () => document.documentElement !== null && document.documentElement.hasAttribute("data-dubla-x");
  for (const [name, value] of [["hidden", false], ["visibilityState", "visible"]]) {
    const real = Object.getOwnPropertyDescriptor(Document.prototype, name);
    Object.defineProperty(Document.prototype, name, {
      configurable: true,
      enumerable: real.enumerable,
      get() { return dubbing() ? value : real.get.call(this); },
    });
  }
  const hasFocus = Document.prototype.hasFocus;
  Document.prototype.hasFocus = function () { return dubbing() || hasFocus.call(this); };
  for (const type of ["visibilitychange", "blur"]) {
    window.addEventListener(type, (event) => {
      if (dubbing() && (type === "visibilitychange" || event.target === window)) event.stopImmediatePropagation();
    }, true);
  }
})();
