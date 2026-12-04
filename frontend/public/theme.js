// Sets the theme before the page draws (docs/spec.md → Frontend structure → Restyle → Day and night):
// the choice saved by the toggle, otherwise the system's setting. A plain script, not a module, so it
// runs before main.tsx.
(function () {
  var theme = null;
  try {
    theme = localStorage.getItem("cc-theme");
  } catch (e) {
    theme = null;
  }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.dataset.theme = theme;
})();
