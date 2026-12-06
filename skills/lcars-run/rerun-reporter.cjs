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

  onFinished() {
    const reruns = [...this.retries.values()].reduce((sum, count) => sum + count, 0);
    fs.writeFileSync(process.env.LCARS_RERUN_REPORT_FILE, JSON.stringify({ reruns }));
  }
};
