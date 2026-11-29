// Build nookfm/web/ubo/scriptlets.json from a checkout of gorhill/uBlock (GPLv3).
// usage: node scripts/build_ubo_scriptlets.mjs /path/to/uBlock nookfm/web/ubo/scriptlets.json
// The scriptlet source is uBlock Origin's own code, Copyright (C) Raymond Hill, GPLv3. See nookfm/web/ubo/LICENSE.
import { writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [root, out] = process.argv.slice(2);
const base = await import(pathToFileURL(`${root}/src/js/resources/base.js`).href);
await import(pathToFileURL(`${root}/src/js/resources/scriptlets.js`).href);
const res = {};
for (const d of base.registeredScriptlets) {
    res[d.name] = {
        code: d.fn.toString(),
        deps: (d.dependencies || []).filter(x => typeof x === 'string'),
        aliases: d.aliases || [],
        world: d.world || 'MAIN',
        trust: !!d.requiresTrust,
    };
}
writeFileSync(out, JSON.stringify({ source: 'https://github.com/gorhill/uBlock', license: 'GPL-3.0-or-later', scriptlets: res }));
console.log(Object.keys(res).length, 'scriptlets');

// Redirect resources (neutered replacements for ad scripts, empty gifs, ...), from src/web_accessible_resources.
import { readFileSync, existsSync } from 'node:fs';
const rr = (await import(pathToFileURL(`${root}/src/js/redirect-resources.js`).href)).default;
const mimeOf = n => n.endsWith('.js') ? 'application/javascript' : n.endsWith('.gif') ? 'image/gif' : n.endsWith('.png') ? 'image/png'
    : n.endsWith('.css') ? 'text/css' : n.endsWith('.json') ? 'application/json' : n.endsWith('.xml') ? 'text/xml'
    : n.endsWith('.mp3') ? 'audio/mpeg' : n.endsWith('.mp4') ? 'video/mp4' : n.endsWith('.html') ? 'text/html' : 'text/plain';
const resources = {};
for (const [name, d] of rr) {
    const f = `${root}/src/web_accessible_resources/${name}`;
    if (!existsSync(f) || name.endsWith('.html')) continue;
    const buf = readFileSync(f);
    resources[name] = { aliases: d.alias ? [].concat(d.alias) : [], mime: mimeOf(name), b64: buf.toString('base64') };
}
writeFileSync(out.replace('scriptlets.json', 'resources.json'), JSON.stringify({ source: 'https://github.com/gorhill/uBlock', license: 'GPL-3.0-or-later', resources }));
console.log(Object.keys(resources).length, 'resources');
