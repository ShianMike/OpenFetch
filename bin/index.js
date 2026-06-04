#!/usr/bin/env node

const { execSync, spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

/**
 * Resolves the correct Python executable to run OpenFetch.
 * Checks the local .venv directory first, then system python3 and python.
 */
function getPythonExecutable() {
  // Check for local virtual environment python first (handles local checkouts)
  const venvPython = process.platform === 'win32'
    ? path.resolve(__dirname, '..', '.venv', 'Scripts', 'python.exe')
    : path.resolve(__dirname, '..', '.venv', 'bin', 'python');

  if (fs.existsSync(venvPython)) {
    return venvPython;
  }

  // Check for python3 in system PATH
  try {
    execSync('python3 --version', { stdio: 'ignore' });
    return 'python3';
  } catch (e) {}

  // Check for python in system PATH
  try {
    execSync('python --version', { stdio: 'ignore' });
    return 'python';
  } catch (e) {}

  throw new Error('Python 3.9+ was not found on your system. Please install Python and add it to your PATH.');
}

try {
  const pythonBin = getPythonExecutable();
  const args = process.argv.slice(2);

  // Execute openfetch.cli.main module with inherited standard I/O (required for interactive TUI)
  const child = spawn(pythonBin, ['-m', 'openfetch.cli.main', ...args], {
    stdio: 'inherit'
  });

  child.on('exit', (code) => {
    process.exit(code ?? 0);
  });

  child.on('error', (err) => {
    console.error('Failed to start OpenFetch Python process:', err.message);
    process.exit(1);
  });
} catch (err) {
  console.error('Error:', err.message);
  process.exit(1);
}
