// Execute the real TypeScript worker in a worker-like VM context without a
// browser; validates arithmetic and fixed payload bounds, not thermal behavior.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { performance } from "node:perf_hooks";
import ts from "typescript";

const code = ts.transpileModule(
  fs.readFileSync(new URL("../src/computeWorker.ts", import.meta.url), "utf8"),
  { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }
).outputText;
function execute(data) {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error("worker test timed out")), 3000);
    const context = vm.createContext({
      exports: {}, performance, setTimeout,
      postMessage(message) {
        if (message.kind === "done" || message.kind === "error") {
          clearTimeout(timeout); resolve(message);
        }
      }
    });
    vm.runInContext(code, context);
    context.onmessage({data});
  });
}
for (const seed of [0, 1, 0xffffffff, 2165703038]) {
  const result = await execute({template:"synthetic-v1", seed, iterations:1_000_000});
  let expected = BigInt(seed);
  for (let i=0;i<1_000_000;i++) expected=(1664525n*expected+1013904223n)&0xffffffffn;
  assert.equal(result.kind,"done");
  assert.equal(result.result_uint32, Number(expected));
  assert.equal(result.iterations, 1_000_000);
  assert.ok(result.elapsed_ms>=1 && result.elapsed_ms<=30000);
}
for (const invalid of [
  { template:"anything", seed:1, iterations:1_000_000 },
  { template:"synthetic-v1", seed:0, iterations:5 },
  { template:"synthetic-v1", seed:0x100000000, iterations:1_000_000 },
  { template:"synthetic-v1", seed:-1, iterations:1_000_000 },
]) {
  assert.equal((await execute(invalid)).kind,"error");
}
console.log("PASS: real worker source, four arithmetic vectors, four malformed payloads (VM test, not browser)");
