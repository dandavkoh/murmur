// Starts the E2E backend (e2e/stack.py) for Playwright's webServer.
// Default: in the app image (Docker), so PDF rendering works on every host exactly as in
// production; current sources from backend/ are mounted over the image's copy.
// Killing the docker CLI does not stop the container (Windows), so teardown.js removes it.
// E2E_BACKEND=local runs it with uv instead (needs ffmpeg and the WeasyPrint libs).
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const port = process.env.E2E_API_PORT ?? "8765";
const name = "murmur-e2e";
const sh = { stdio: "inherit", shell: false };

function run(cmd, args, opts) {
  const child = spawn(cmd, args, { ...sh, ...opts });
  child.on("exit", (code) => process.exit(code ?? 1));
}

if (process.env.E2E_BACKEND === "local") {
  run("uv", ["run", "python", "../e2e/stack.py"], {
    cwd: path.join(root, "backend"),
    env: { ...process.env, E2E_API_PORT: port },
    shell: process.platform === "win32",
  });
} else {
  const build = spawnSync("docker", ["build", "-q", "-t", name, root], sh);
  if (build.status !== 0) process.exit(build.status ?? 1);
  spawnSync("docker", ["rm", "-f", name], { stdio: "ignore" }); // leftover of an aborted run
  const mount = (src, dst) => ["--mount", `type=bind,src=${path.join(root, src)},dst=${dst},readonly`];
  run("docker", [
    "run", "--rm", "--no-healthcheck", "--name", name, "-p", `127.0.0.1:${port}:${port}`,
    "-e", `E2E_API_PORT=${port}`, "-e", "E2E_API_HOST=0.0.0.0",
    ...mount("backend/app", "/app/app"),
    ...mount("backend/tests", "/app/tests"),
    ...mount("e2e/stack.py", "/app/e2e_stack.py"),
    name, "python", "e2e_stack.py",
  ]);
}
