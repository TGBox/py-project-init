import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { zipSync } from 'fflate';

// The Chrome Web Store expects a ZIP file with manifest.json at the top level
const { name, version } = JSON.parse(await readFile('package.json', 'utf8'));
const files = {};
for (const entry of await readdir('dist', { recursive: true, withFileTypes: true })) {
  if (!entry.isFile()) continue;
  const file = path.join(entry.parentPath, entry.name);
  files[path.relative('dist', file).replaceAll(path.sep, '/')] = await readFile(file);
}

const target = path.join('packages', `${name}-${version}.zip`);
await mkdir('packages', { recursive: true });
await writeFile(target, zipSync(files));
console.log(`Paket erstellt: ${target}`);
