// Playwright globalTeardown: remove the Docker backend (killing `docker run` does not stop it).
const { spawnSync } = require("node:child_process");

module.exports = () => {
  if (process.env.E2E_BACKEND !== "local") {
    spawnSync("docker", ["rm", "-f", "murmur-e2e"], { stdio: "ignore" });
  }
};
