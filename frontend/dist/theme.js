/* Apply the stored colour mode before the first paint; the full theme follows when the app loads.
   A file of its own because the engine's content security policy allows no inline scripts. */
try {
  var m = localStorage.getItem("kernelagent.mode") || "dark";
  if (m === "auto") m = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.mode = m;
} catch (e) { document.documentElement.dataset.mode = "dark"; }
