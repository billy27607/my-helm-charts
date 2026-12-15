// Run by the xcarve chart's pendant-config init container (node), after the
// pendant is unpacked in /pendant: patches pendant 1.2.0's minified
// assets/dynamic-scene.*.js so hold-to-move stops when nothing is pressed
// (see pendant-jog-safety.js), and adds that script to index.html.
// Every patch must match exactly once, or the pod does not start: an
// unpatched pendant can jog into the end of an axis.
const fs = require('fs');
const path = require('path');

const dir = process.argv[2] || '/pendant';
const assets = path.join(dir, 'assets');
const files = fs.readdirSync(assets).filter((f) => /^dynamic-scene\..*\.js$/.test(f));
if (files.length !== 1) throw new Error('expected one assets/dynamic-scene.*.js, found ' + files.length);
const file = path.join(assets, files[0]);
let js = fs.readFileSync(file, 'utf8');

const patches = [
  {
    // Smooth-jog loop: before sending each move, stop (and forget the held
    // axes) unless something is pressed.
    name: 'jog loop dead-man',
    re: /(async\(\{reducedDelay:\w+=!1\}\)=>\{if\(!(\w+)\.jogging\)return;)/g,
    to: (m, head, c) =>
      head + `if(window.xcJogAllowed&&!window.xcJogAllowed()){${c}.jogging=!1,${c}.speed=0,${c}.axes={};return}`,
  },
  {
    // clearSmoothJog (also run by the 1 s no-ack timeout) left the held axes
    // behind, so the next press of the same direction was ignored.
    name: 'clearSmoothJog forgets axes',
    re: /(\w+)\.jogging=!1,\1\.speed=0\}/g,
    to: (m, c) => `${c}.jogging=!1,${c}.speed=0,${c}.axes={}}`,
  },
  {
    // Tile release outside its bounds called an undefined cancel() and
    // threw, leaving the shared "down" state stuck (next press ignored).
    // Treat it as a cancelled press instead.
    name: 'release outside tile',
    re: /\{(\w+)\.cancel\(\);return\}/g,
    to: (m, n) => `{${n}.down=!1,document.body.removeEventListener("pointerup",${n}.bodyRelease);return}`,
  },
];

for (const p of patches) {
  const n = (js.match(p.re) || []).length;
  if (n !== 1) throw new Error(`pendant patch "${p.name}": ${n} matches, expected 1`);
  js = js.replace(p.re, p.to);
  console.log('Patched: ' + p.name);
}
fs.writeFileSync(file, js);

const indexFile = path.join(dir, 'index.html');
const index = fs.readFileSync(indexFile, 'utf8');
if (!index.includes('</body>')) throw new Error('index.html has no </body>');
fs.writeFileSync(indexFile, index.replace('</body>', '<script src="./jog-safety.js"></script>\n  </body>'));
console.log('Added jog-safety.js to index.html');
