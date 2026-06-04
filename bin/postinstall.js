#!/usr/bin/env node

const { spawnSync } = require('child_process');
const path = require('path');
const fs = require('fs');

const packageRoot = path.resolve(__dirname, '..');
const venvDir = path.join(packageRoot, '.venv');
const venvPython = process.platform === 'win32'
  ? path.join(venvDir, 'Scripts', 'python.exe')
  : path.join(venvDir, 'bin', 'python');

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    cwd: packageRoot,
    stdio: options.stdio || 'inherit',
    encoding: 'utf8',
  });

  if (result.error) {
    throw result.error;
  }

  if (result.status !== 0) {
    throw new Error(`${command} ${args.join(' ')} exited with code ${result.status}`);
  }

  return result;
}

function checkPython(candidate) {
  const code = [
    'import sys',
    'ok = sys.version_info >= (3, 9)',
    'print(sys.executable if ok else "")',
    'raise SystemExit(0 if ok else 1)',
  ].join('; ');

  const result = spawnSync(candidate.command, [...candidate.args, '-c', code], {
    cwd: packageRoot,
    stdio: ['ignore', 'pipe', 'ignore'],
    encoding: 'utf8',
  });

  if (result.status !== 0) {
    return null;
  }

  return {
    command: candidate.command,
    args: candidate.args,
    executable: result.stdout.trim(),
  };
}

function findPython() {
  const candidates = [];

  if (process.env.PYTHON) {
    candidates.push({ command: process.env.PYTHON, args: [] });
  }

  if (process.platform === 'win32') {
    candidates.push({ command: 'py', args: ['-3'] });
  }

  candidates.push(
    { command: 'python3', args: [] },
    { command: 'python', args: [] },
  );

  for (const candidate of candidates) {
    const python = checkPython(candidate);
    if (python) {
      return python;
    }
  }

  throw new Error('Python 3.9+ was not found. Install Python 3.9+ and make it available on PATH.');
}

if (process.env.OPENFETCH_SKIP_PYTHON_INSTALL === '1') {
  console.log('OpenFetch Python dependency install skipped by OPENFETCH_SKIP_PYTHON_INSTALL=1.');
  process.exit(0);
}

try {
  const python = findPython();

  if (!fs.existsSync(venvPython)) {
    console.log(`Creating OpenFetch Python environment at ${venvDir}`);
    run(python.command, [...python.args, '-m', 'venv', venvDir]);
  }

  console.log('Installing OpenFetch Python dependencies...');
  run(venvPython, ['-m', 'pip', 'install', '--disable-pip-version-check', '.']);
} catch (error) {
  console.error(`OpenFetch postinstall failed: ${error.message}`);
  console.error('You can retry manually with: python -m pip install .');
  process.exit(1);
}
