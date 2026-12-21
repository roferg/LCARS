const fs = require('node:fs');
const path = require('node:path');
const {channel} = require('node:diagnostics_channel');

if (process.env.LCARS_NODE_EXECUTION_REPORT) {
  const files = {};
  // Completion includes skipped declarations; the reader also checks the
  // runner's skip totals before crediting a file.
  channel('tracing:node.test:end').subscribe(({file, type}) => {
    if (type === 'test' && file) files[file] = (files[file] || 0) + 1;
  });
  process.on('exit', () => {
    // An isolated child's harness root also completes under its entry file.
    // Subtract that one synthetic record without interpreting any test names.
    if (process.env.NODE_TEST_CONTEXT === 'child-v8' && process.argv[1]) {
      const entry = path.resolve(process.argv[1]);
      if (files[entry]) files[entry] -= 1;
    }
    fs.writeFileSync(`${process.env.LCARS_NODE_EXECUTION_REPORT}.${process.pid}.node.json`,
      JSON.stringify({complete: true, files}));
  });
}
