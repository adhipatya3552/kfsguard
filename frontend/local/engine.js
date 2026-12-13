// Dedicated worker. The only executable Python comes from the installed app.
importScripts("./pyodide.js");

async function start() {
  const base = new URL("./", self.location.href).href;
  const [runtime, modules, bridge] = await Promise.all([
    self.loadPyodide({ indexURL: base }),
    fetch("./engine.json").then(r => r.json()),
    fetch("./bridge.py").then(r => r.text()),
  ]);
  runtime.FS.mkdirTree("backend");
  runtime.FS.writeFile("backend/__init__.py", "");
  for (const [name, source] of Object.entries(modules))
    runtime.FS.writeFile("backend/" + name + ".py", source);
  runtime.runPython(bridge);
  const evaluate = runtime.globals.get("evaluate_document");
  self.onmessage = ({ data: { id, payload } }) => {
    try {
      const result = JSON.parse(evaluate(JSON.stringify(payload)));
      self.postMessage({ id, result });
    } catch {
      self.postMessage({ id, error: "Unable to process these figures. Check the document and values." });
    }
  };
  self.postMessage({ ready: true });
}

start().catch(error => {
  console.error("Failed to load the loan engine", error);
  self.postMessage({ error: "Loan engine failed to load. Reconnect and reload the page." });
});
