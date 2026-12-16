// Builds the pendant CNCjs serves, like the xcarve chart's init containers.
// Run by the xcarve role in the CNCjs image:
//   /release        unpacked release zip (read-only)
//   /pendant-config config.json, connection.json, camera and jog-safety files
//   /pendant        output, emptied and rebuilt
const fs = require('fs');
const path = require('path');

const out = '/pendant';
for (const f of fs.readdirSync(out)) fs.rmSync(path.join(out, f), { recursive: true, force: true });

// The release zip has one top-level folder
const top = fs.readdirSync('/release').filter((f) => fs.statSync(path.join('/release', f)).isDirectory());
if (top.length !== 1) throw new Error('expected one folder in the release zip, found ' + top.length);
fs.cpSync(path.join('/release', top[0]), out, { recursive: true });
if (!fs.existsSync(path.join(out, 'index.html'))) throw new Error('pendant has no index.html');

// config.json: ours (or the release's example) with the connection applied on top
const custom = '/pendant-config/config.json';
const base = fs.existsSync(custom) ? custom : path.join(out, 'config.example.json');
const config = JSON.parse(fs.readFileSync(base, 'utf8'));
config.cncjs = Object.assign({}, config.cncjs, JSON.parse(fs.readFileSync('/pendant-config/connection.json', 'utf8')));
fs.writeFileSync(path.join(out, 'config.json'), JSON.stringify(config, null, 2));
console.log('Wrote config.json from ' + base + ', cncjs:', JSON.stringify(config.cncjs));

if (fs.existsSync('/pendant-config/open-camera.js')) {
  fs.copyFileSync('/pendant-config/camera.html', path.join(out, 'camera.html'));
  fs.copyFileSync('/pendant-config/open-camera.js', path.join(out, 'open-camera.js'));
  const indexFile = path.join(out, 'index.html');
  const index = fs.readFileSync(indexFile, 'utf8');
  if (!index.includes('</body>')) throw new Error('index.html has no </body>');
  fs.writeFileSync(indexFile, index.replace('</body>', '<script src="./open-camera.js"></script>\n  </body>'));
  console.log('Added camera.html and open-camera.js');
}

if (fs.existsSync('/pendant-config/jog-safety-patch.js')) {
  fs.copyFileSync('/pendant-config/jog-safety.js', path.join(out, 'jog-safety.js'));
  require('/pendant-config/jog-safety-patch.js');   // patches /pendant; throws if a patch doesn't match
}
