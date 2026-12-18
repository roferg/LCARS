const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawnSync} = require('node:child_process');

// flock belongs to the inherited open-file description, so the runner keeps
// the lock after Python exits. Even a killed runner releases it automatically.
const acquire = `
import fcntl, socket, sys
fcntl.flock(3, fcntl.LOCK_EX)
if sys.argv[2] == "local":
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        with socket.socket(family) as sock:
            sock.settimeout(.2)
            if sock.connect_ex((host, int(sys.argv[1]))) == 0:
                sys.exit(2)
`;

class WebServerReporter {
  constructor() {
    this.locks = [];
    this.assertions = [];
  }

  version() { return 'v2'; }
  printsToStdio() { return false; }

  environment(reason) {
    const report = process.env.PLAYWRIGHT_JSON_OUTPUT_NAME;
    if (report)
      fs.writeFileSync(`${report}.environment.json`, JSON.stringify({reason}));
    console.error(`lcars-webserver: ENVIRONMENT FAILURE: ${reason}`);
    process.exit(96);
  }

  onConfigure(config) {
    try {
      // FullConfig.webServer hides arrays as null. Playwright's attached full
      // configuration is required to cover those too; never guess from source.
      const full = Object.getOwnPropertySymbols(config).map(key => config[key])
        .find(value => value && value.config === config && Array.isArray(value.webServers));
      if (!full)
        return this.environment('could not measure the runner webServer configuration');
      const servers = full.webServers;
      if (!servers.length)
        return;
      const ports = new Map();
      for (const server of servers) {
        const url = server.url ? new URL(server.url) : null;
        const port = Number(server.port || (url && (url.port || (url.protocol === 'https:' ? 443 : 80))));
        if (!Number.isInteger(port) || port < 1 || port > 65535)
          return this.environment('webServer has no measurable listening port');
        const local = !url || ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
        ports.set(port, local || ports.get(port));
      }
      const directory = process.env.LCARS_SERVER_LOCK_DIR ||
        path.join(os.homedir(), '.cache', 'lcars', 'server-locks');
      fs.mkdirSync(directory, {recursive: true, mode: 0o700});
      for (const [port, local] of [...ports].sort(([a], [b]) => a - b)) {
        const fd = fs.openSync(path.join(directory, `${port}.lock`),
          fs.constants.O_CREAT | fs.constants.O_RDWR | fs.constants.O_NOFOLLOW, 0o600);
        this.locks.push(fd);
        const result = spawnSync('python3', ['-c', acquire, String(port), local ? 'local' : 'remote'],
          {stdio: ['ignore', 'pipe', 'pipe', fd]});
        if (result.status === 2)
          return this.environment(`webServer port ${port} is already occupied by an external server; origin is unproven`);
        if (result.error || result.status !== 0)
          return this.environment(`could not acquire webServer port ${port}: ${result.error || result.stderr}`);
      }
    } catch (error) {
      this.environment(`webServer isolation could not be established: ${error.message}`);
    }
  }

  onStepEnd(test, result, step) {
    if (step.category === 'expect' && step.error) {
      this.assertions.push({
        testId: test.id, retry: result.retry, message: step.error.message,
      });
    }
  }

  onEnd() {
    const report = process.env.PLAYWRIGHT_JSON_OUTPUT_NAME;
    if (report)
      fs.writeFileSync(`${report}.assertions.json`, JSON.stringify(this.assertions));
  }

  onExit() {
    for (const fd of this.locks)
      fs.closeSync(fd);
    this.locks = [];
  }
}

module.exports = WebServerReporter;
