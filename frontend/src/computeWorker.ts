// Fixed synthetic arithmetic only. No networking, dynamic code, arbitrary
// customer input, GPU, external scripts, or background execution.
type FixedWork = { template: "synthetic-v1"; seed: number; iterations: number };
type WorkerContext = {
  onmessage: ((e: MessageEvent<FixedWork>) => void) | null;
  postMessage: (value: unknown) => void;
};
const ctx = globalThis as unknown as WorkerContext;
const ITERATIONS = 1_000_000;
const WORK_SLICE_MS = 10;
const PAUSE_MS = 90;
let started = false;

ctx.onmessage = ({ data }) => {
  if (started) return;
  started = true;
  if (!data || data.template !== "synthetic-v1" ||
      !Number.isInteger(data.seed) || data.seed < 0 || data.seed > 0xffffffff ||
      data.iterations !== ITERATIONS) {
    ctx.postMessage({ kind: "error" });
    return;
  }
  let x = data.seed >>> 0;
  let position = 0;
  let activeMs = 0;
  function step() {
    const start = performance.now();
    // Check time after small batches, not every operation. This is a bounded
    // best-effort time slice, NOT an exact CPU utilization/thermal guarantee.
    while (position < ITERATIONS) {
      const next = Math.min(ITERATIONS, position + 4096);
      for (; position < next; position++)
        x = (Math.imul(x, 1664525) + 1013904223) >>> 0;
      if (performance.now() - start >= WORK_SLICE_MS) break;
    }
    activeMs += performance.now() - start;
    if (position === ITERATIONS) {
      ctx.postMessage({
        kind: "done", iterations: ITERATIONS, result_uint32: x,
        elapsed_ms: Math.max(1, Math.ceil(activeMs)),
      });
    } else {
      ctx.postMessage({ kind: "progress", progress: position / ITERATIONS });
      setTimeout(step, PAUSE_MS);
    }
  }
  step();
};
export {};
