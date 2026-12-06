// Sets the theme before the page draws (docs/spec.md → Frontend structure → Restyle → Day and night):
// the choice saved by the toggle, otherwise day (the system's setting is not followed). A plain script, not a module, so it
// runs before main.tsx.
(function () {
  var theme = null;
  try {
    theme = localStorage.getItem("cc-theme");
  } catch (e) {
    theme = null;
  }
  if (theme !== "light" && theme !== "dark") {
    theme = "light";
  }
  document.documentElement.dataset.theme = theme;
})();
