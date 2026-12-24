---
name: node-esm-js-extension
description: In Node ESM TypeScript projects, relative imports must end in .js even though the source file is .ts
type: pitfall
domain: typescript
updated: 2026-11-03
---

With `"type": "module"` and `moduleResolution: Node16`, a relative import in `.ts` source must be written with the `.js` extension (`import { x } from "./x.js"`).

**Why:** tsc leaves import specifiers untouched and Node resolves the emitted file name, so `./x` or `./x.ts` fails at runtime.
**How to apply:** Always write `.js` in relative imports; tests that import `.ts` directly need a loader.
