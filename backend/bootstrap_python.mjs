import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream, lstatSync } from 'node:fs';
import { mkdir, mkdtemp, realpath, rename, rm } from 'node:fs/promises';
import { machine } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const archiveUrl = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261124/'
  + 'cpython-3.12.16%2B20261124-x86_64-pc-windows-msvc-install_only_stripped.tar.gz';
const archiveSha256 = '96694b50dcfde13d56e40346ddaa552a9cd650290e9b933cecf83c1d82226960';
const runtimeDirectory = fileURLToPath(new URL('../.runtime', import.meta.url));

function pythonIsReady(executable, args = []) {
  const versionProbe = 'import sys, ensurepip, venv; print("StudyPath-Python-3.12" if sys.version_info[:2] == (3, 12) else "")';
  const result = spawnSync(executable, [...args, '-I', '-c', versionProbe], {
    encoding: 'utf8', windowsHide: true, timeout: 10_000,
    env: { ...process.env, PYTHON_MANAGER_AUTOMATIC_INSTALL: 'false' },
  });
  return result.status === 0 && result.stdout.trim() === 'StudyPath-Python-3.12';
}

function runWindowsTool(name, args) {
  const executable = join(process.env.SystemRoot, 'System32', name);
  const result = spawnSync(executable, args, { stdio: 'inherit', windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${name} exited with code ${result.status}.`);
}

async function preparePortablePython() {
  if (process.platform !== 'win32' || machine() !== 'x86_64') {
    throw new Error('Automatic Python setup requires Windows x64. Install Python 3.12 for your platform.');
  }

  await mkdir(runtimeDirectory, { recursive: true });
  const root = await realpath(runtimeDirectory);
  const destination = join(root, 'python-3.12');
  const python = join(destination, 'python.exe');
  if (lstatSync(destination, { throwIfNoEntry: false })) {
    if (pythonIsReady(python)) return python;
    const backup = join(root, `python-incomplete-${process.pid}-${Date.now()}`);
    await rename(destination, backup);
    console.warn(`Preserving unusable local Python as ${backup}; downloading a replacement.`);
  }

  const staging = await mkdtemp(join(root, 'python-download-'));
  try {
    const archive = join(staging, 'python.tar.gz');
    console.log('Downloading Python 3.12.16 for StudyPath (first launch)...');
    runWindowsTool('curl.exe', [
      '--fail', '--silent', '--show-error', '--location', '--proto', '=https', '--proto-redir', '=https',
      '--retry', '2', '--connect-timeout', '20', '--max-time', '300', '--output', archive, archiveUrl,
    ]);

    const hash = createHash('sha256');
    for await (const chunk of createReadStream(archive)) hash.update(chunk);
    if (hash.digest('hex') !== archiveSha256) {
      throw new Error('The Python download failed the SHA-256 check. Run StudyPath again to retry.');
    }

    console.log('Preparing the local Python runtime...');
    runWindowsTool('tar.exe', ['-xzf', archive, '-C', staging]);
    const extracted = join(staging, 'python');
    if (!pythonIsReady(join(extracted, 'python.exe'))) {
      throw new Error('The extracted Python could not start with venv and ensurepip.');
    }

    try {
      await rename(extracted, destination);
    } catch (error) {
      if (!pythonIsReady(python)) throw error;
    }
  } finally {
    const resolvedStaging = await realpath(staging);
    if (dirname(resolvedStaging) === root) {
      await rm(resolvedStaging, { recursive: true, force: true });
    }
  }
  return python;
}

async function pythonCommand() {
  const localPython = join(runtimeDirectory, 'python-3.12', 'python.exe');
  if (pythonIsReady(localPython)) return [localPython];

  // Query the Windows launcher before trying to run 3.12. Some py.exe versions
  // can download a runtime automatically when no Python is installed.
  const registered = spawnSync('py.exe', ['-0p'], { encoding: 'utf8', windowsHide: true, timeout: 10_000 });
  if (registered.status === 0 && /^\s*-(?:V:)?3\.12(?=[\s.-])/m.test(registered.stdout)
      && pythonIsReady('py.exe', ['-3.12'])) return ['py.exe', '-3.12'];
  if (pythonIsReady('python.exe')) return ['python.exe'];
  return [await preparePortablePython()];
}

try {
  const [nodeMajor, nodeMinor] = process.versions.node.split('.').map(Number);
  if (nodeMajor < 22 || (nodeMajor === 22 && nodeMinor < 12)) {
    throw new Error('Run StudyPath using run.bat to prepare a compatible Node.js runtime.');
  }

  const [python, ...args] = await pythonCommand();
  const result = spawnSync(python, [...args, '-m', 'backend.launcher', ...process.argv.slice(2)], {
    stdio: 'inherit', windowsHide: true,
  });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
} catch (error) {
  console.error(`Could not start StudyPath. ${error.message}`);
  process.exitCode = 1;
}
