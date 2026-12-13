const fs = require('node:fs');

module.exports = class RerunReporter {
  constructor() {
    this.retries = new Map();
  }

  onTaskUpdate(packs) {
    for (const [id, result] of packs) {
      if (result && result.retryCount > 0) {
        this.retries.set(id, Math.max(this.retries.get(id) || 0, result.retryCount));
      }
    }
  }

  // Vitest renamed this hook. v3 and earlier call onFinished; v4+ call
  // onTestRunEnd and NEVER call onFinished — so on vitest 5.1.2 (the captain's
  // installed version) this reporter wrote NOTHING and every proof leg was
  // recorded as unmeasured. Measured, not inferred: a probe reporter carrying
  // both hooks fired onTestRunEnd and not onFinished.
  // onTaskUpdate still fires on v5 and still carries retryCount (probed: it saw
  // retryCount=2 on a retrying test), so the COUNT was never wrong — only the
  // write was missing. Both hooks therefore share one writer, and it is
  // idempotent so a version that somehow called both cannot double-report.
  write(errors = []) {
    if (this.written) return;
    this.written = true;
    const reruns = [...this.retries.values()].reduce((sum, count) => sum + count, 0);
    const unhandled = (errors || []).map(error => ({
      name: error.name, message: error.message, stack: error.stack,
    }));
    fs.writeFileSync(process.env.LCARS_RERUN_REPORT_FILE,
      JSON.stringify({ reruns, errors: unhandled }));
  }

  onFinished(_files, errors = []) {
    this.write(errors);
  }

  onTestRunEnd(_testModules, unhandledErrors = []) {
    this.write(unhandledErrors);
  }
};
