// Build terisolasi khusus Crypto Lab -> athenaa/app/web/static/crypto.html
// Menyalin bundle JS/CSS ke static/assets tanpa pernah menghapus aset Raycast atau menimpa index.html.

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');

const ROOT = __dirname;
const DIST = path.join(ROOT, 'dist');
const STATIC_DIR = path.join(ROOT, 'athenaa', 'app', 'web', 'static');
const STATIC_ASSETS = path.join(STATIC_DIR, 'assets');
const CRYPTO_HTML = path.join(STATIC_DIR, 'crypto.html');
const PROTECTED_HTML = ['index.html', 'home.html', 'commands.html', '404.html'];
const PROTECTED_ASSETS = new Set(['athenaa-raycast-v66.css', 'athenaa-raycast-v66.js', 'aistudio']);

const beforeSnapshots = new Map();
for (const name of PROTECTED_HTML) {
  const fp = path.join(STATIC_DIR, name);
  if (fs.existsSync(fp)) {
    beforeSnapshots.set(name, fs.readFileSync(fp, 'utf-8'));
  }
}

execSync('npx vite build', { stdio: 'inherit', cwd: ROOT });

const builtHtmlPath = path.join(DIST, 'index.html');
if (!fs.existsSync(builtHtmlPath)) {
  throw new Error('dist/index.html tidak ditemukan setelah vite build');
}

const builtHtml = fs.readFileSync(builtHtmlPath, 'utf-8');
fs.writeFileSync(CRYPTO_HTML, builtHtml, 'utf-8');

if (!fs.existsSync(STATIC_ASSETS)) {
  fs.mkdirSync(STATIC_ASSETS, { recursive: true });
}

for (const existing of fs.readdirSync(STATIC_ASSETS)) {
  if (!PROTECTED_ASSETS.has(existing) && /^index-.*\.(js|css)$/.test(existing)) {
    fs.rmSync(path.join(STATIC_ASSETS, existing), { force: true });
  }
}

const distAssets = path.join(DIST, 'assets');
if (fs.existsSync(distAssets)) {
  for (const assetFile of fs.readdirSync(distAssets)) {
    if (PROTECTED_ASSETS.has(assetFile)) continue;
    fs.copyFileSync(path.join(distAssets, assetFile), path.join(STATIC_ASSETS, assetFile));
  }
}

for (const [name, original] of beforeSnapshots.entries()) {
  const current = fs.readFileSync(path.join(STATIC_DIR, name), 'utf-8');
  if (current !== original) {
    throw new Error(`Pelanggaran integritas: ${name} berubah saat build!`);
  }
}

console.log(`Crypto Lab berhasil di-build ke ${CRYPTO_HTML}`);
