// Generates from docs/api/openapi.yaml (npm run schemas):
//   src/api/schemas.js     the schemas, to read and to diff
//   src/api/validators.js  the same schemas compiled to checking functions
//
// Compiled ahead of time because ajv compiles a schema with new Function(),
// and the page's Content-Security-Policy (script-src 'self') forbids eval.
//
// The client checks every server response against these schemas at run time:
// it is what static typing would check at build time, checked instead against
// what the server actually sent. The file is generated, never edited by hand,
// and the pipeline fails if regenerating it gives a difference.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { load as loadYaml } from 'js-yaml';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
import standaloneCode from 'ajv/dist/standalone/index.js';

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const spec = loadYaml(readFileSync(here('../../docs/api/openapi.yaml'), 'utf8'));

// References are rewritten to local ones that ajv resolves against the root
const local = (value) =>
    JSON.parse(JSON.stringify(value).replaceAll('#/components/schemas/', '#/definitions/'));

const components = local(spec.components.schemas);

// Extensible enumerations. openapi.yaml promises that new values may appear
// without a new API version and that the client shows an unknown value instead
// of failing. With `enum` kept, ajv would reject a whole list of bookings over
// one new status, so these are checked as plain strings and the components
// decide how to show an unknown value. Any enum not listed here stays strict.
const EXTENSIBLE_ENUMS = ['BookingStatus', 'Species', 'HostStatus', 'Role'];
for (const name of EXTENSIBLE_ENUMS) {
    if (!components[name]?.enum) throw new Error(`Enum ${name} is missing from openapi.yaml`);
    delete components[name].enum;
}

// Successful JSON responses by operationId: list pages are described inline in
// the paths, so they have no component of their own. Both 200 and 201 of one
// operation share a schema in this API; a difference would be an error here.
const operations = {};
for (const item of Object.values(spec.paths)) {
    for (const operation of Object.values(item)) {
        if (!operation?.operationId) continue;
        const schemas = Object.entries(operation.responses)
            .filter(([code]) => code.startsWith('2'))
            .map(([, response]) => response.content?.['application/json']?.schema)
            .filter(Boolean)
            .map((schema) => JSON.stringify(local(schema)));
        if (new Set(schemas).size > 1) {
            throw new Error(`${operation.operationId}: 2xx responses have different schemas`);
        }
        if (schemas.length) operations[operation.operationId] = JSON.parse(schemas[0]);
    }
}

const sorted = (object) =>
    Object.fromEntries(
        Object.keys(object)
            .sort()
            .map((key) => [key, object[key]]),
    );

const HEADER =
    '// ПОРОЖДЁННЫЙ ФАЙЛ. Не править руками.\n' +
    '// Источник: docs/api/openapi.yaml · Пересоздать: npm run schemas\n';

writeFileSync(
    here('../src/api/schemas.js'),
    HEADER +
        `export const definitions = ${JSON.stringify(sorted(components), null, 2)};\n\n` +
        `export const operations = ${JSON.stringify(sorted(operations), null, 2)};\n`,
);

// One root schema holds every component; each operation's response schema is
// added next to them, so '#/definitions/…' references resolve the same way.
const ajv = new Ajv2020({
    allErrors: true,
    strict: false,
    code: { source: true, esm: true, lines: true },
});
addFormats(ajv);
const OP = 'operation:';
const root = { ...sorted(components) };
for (const [name, schema] of Object.entries(sorted(operations))) root[OP + name] = schema;
ajv.addSchema({ $id: 'api', definitions: root });
const exports = {};
for (const name of Object.keys(root)) {
    exports[name.startsWith(OP) ? name.slice(OP.length) : name] = `api#/definitions/${name}`;
}
// ajv's ESM output still calls require() for format checks and string length;
// a browser module has no require, so those become imports of the same modules
const modules = [];
const code = standaloneCode(ajv, exports)
    .replace(/^"use strict";\n/, '')
    .replace(/require\("([^"]+)"\)/g, (_, path) => {
        if (!modules.includes(path)) modules.push(path);
        return `runtime${modules.indexOf(path)}`;
    });
const imports = modules.map((path, i) => `import runtime${i} from '${path}.js';\n`).join('');
writeFileSync(here('../src/api/validators.js'), HEADER + imports + code);

console.log(
    `schemas.js, validators.js: ${Object.keys(components).length} components, ${Object.keys(operations).length} operations`,
);
