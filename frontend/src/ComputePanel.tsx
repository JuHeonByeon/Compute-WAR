import { useCallback, useEffect, useRef, useState } from "react";
import "./compute.css";

type Props = { token: string; platform: string; onCapacity?: () => void };
type Status = {
  consent: boolean; epoch: number; cp: number; capacity_tier: string; compute_bonus: number;
  verified_count: number; active_lease: null | { lease_id: string; expires_at: number; epoch: number };
};
type Lease = {
  lease_id: string; epoch: number; template: "synthetic-v1"; seed: number;
  iterations: number; expires_at: number;
};
type Submit = {
  status: "verified"; duplicate: boolean; cp: number; capacity_tier: string; compute_bonus: number;
};
type Phase = "off" | "starting" | "running" | "verifying" | "complete" | "stopping" | "error";

const API = "/api/v4/compute";
const POLICY = "synthetic-v1";
const ITERATIONS = 1_000_000;
const INITIAL: Status = {
  consent: false, epoch: 0, cp: 0, capacity_tier: "BASE", compute_bonus: 0,
  verified_count: 0, active_lease: null,
};

async function request<T>(token: string, path: string, body?: object, keepalive = false): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8_000);
  try {
    const response = await fetch(API + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store", credentials: "same-origin", keepalive, signal: controller.signal,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result?.error?.message || "요청에 실패했습니다.");
    return result as T;
  } finally { window.clearTimeout(timeout); }
}

function tierName(tier: string) {
  switch (tier) {
    case "MOBILE_DEMO": return "모바일 DEMO";
    case "DESKTOP_HIGH_DEMO": return "PC 상급 DEMO";
    case "DESKTOP_MID_DEMO": return "PC 중급 DEMO";
    case "DESKTOP_LOW_DEMO": return "PC 기본 DEMO";
    default: return "기본";
  }
}

export default function ComputePanel({ token, platform, onCapacity }: Props) {
  const [status, setStatus] = useState<Status>(INITIAL);
  const [phase, setPhase] = useState<Phase>("off");
  const [ready, setReady] = useState(false);
  const [checked, setChecked] = useState(false);
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState("연산 테스트는 꺼져 있습니다.");
  const [elapsed, setElapsed] = useState<number | null>(null);
  const worker = useRef<Worker | null>(null);
  const activeLease = useRef<Lease | null>(null);
  const runEpoch = useRef(0);
  const inFlight = useRef(false);
  const alive = useRef(false);
  const expiry = useRef<number | null>(null);
  const onCapacityRef = useRef(onCapacity);
  onCapacityRef.current = onCapacity;
  const busy = phase === "starting" || phase === "running" || phase === "verifying" || phase === "stopping";
  const cap = platform === "desktop" ? 50 : 10;
  const killWorker = useCallback(() => {
    worker.current?.terminate();
    worker.current = null;
    if (expiry.current !== null) window.clearTimeout(expiry.current);
    expiry.current = null;
  }, []);

  const revoke = useCallback(async (lease: Lease | null = null, keepalive = false) => {
    // Cancel first, then revoke consent. Both are best effort; the server TTL
    // closes residual leases even if the browser no longer has a connection.
    if (lease) {
      try {
        await request(token, "/cancel", { lease_id: lease.lease_id, epoch: lease.epoch }, keepalive);
      } catch { /* revoke below independently */ }
    }
    return request<Status>(token, "/consent", { accepted: false, policy_version: POLICY }, keepalive);
  }, [token]);

  const stop = useCallback((reason: string, immediate = false) => {
    const epoch = ++runEpoch.current;
    const lease = activeLease.current;
    activeLease.current = null;
    killWorker(); // synchronous: worker does not run while awaiting network
    if (alive.current && !immediate) {
      setPhase("stopping"); setChecked(false); setMessage(reason);
    }
    void revoke(lease, immediate).then((s) => {
      if (alive.current && epoch === runEpoch.current) {
        inFlight.current = false;
        setStatus(s); setPhase("off"); setChecked(false); setProgress(0); setMessage(reason);
        onCapacityRef.current?.();
      }
    }).catch(() => {
      if (alive.current && epoch === runEpoch.current) {
        inFlight.current = false;
        setPhase("off"); setChecked(false); setProgress(0);
        setMessage(reason + " 서버 연결이 끊겨 남은 임대는 30초 이내 만료됩니다.");
      }
    });
  }, [killWorker, revoke]);

  useEffect(() => {
    alive.current = true;
    setReady(false); setStatus(INITIAL); setPhase("off"); setChecked(false);
    const mountEpoch = ++runEpoch.current;
    // No resume: a reload or a remount starts OFF and revokes previous consent.
    void revoke(null).then((s) => {
      if (alive.current && runEpoch.current === mountEpoch) { setStatus(s); setReady(true); }
    }).catch(() => {
      if (alive.current && runEpoch.current === mountEpoch) {
        setMessage("서버에서 초기 OFF 상태를 확인하지 못했습니다. 화면을 다시 열어주세요.");
      }
    });
    const hide = () => { if (document.hidden && inFlight.current) stop("화면이 숨겨져 테스트를 중단했습니다."); };
    const close = () => stop("페이지를 닫아 테스트를 중단했습니다.", true);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", close);
    return () => {
      alive.current = false;
      ++runEpoch.current;
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", close);
      const lease = activeLease.current;
      activeLease.current = null; inFlight.current = false; killWorker();
      void revoke(lease, true).catch(() => {});
    };
  }, [killWorker, revoke, stop]);

  async function start() {
    if (!ready || !checked || inFlight.current || document.hidden || !token) return;
    if (typeof Worker === "undefined") {
      setPhase("error"); setChecked(false); setMessage("이 브라우저는 전경 테스트용 Web Worker를 지원하지 않습니다.");
      return;
    }
    const epoch = ++runEpoch.current;
    inFlight.current = true;
    setChecked(false); setPhase("starting"); setProgress(0); setElapsed(null);
    setMessage("고정 합성 테스트 임대를 요청 중입니다.");
    const current = () => alive.current && epoch === runEpoch.current && !document.hidden;
    try {
      const consent = await request<Status>(token, "/consent", { accepted: true, policy_version: POLICY });
      if (!current()) { await revoke(null).catch(() => {}); return; }
      if (!consent.consent) throw new Error("서버에서 테스트 동의를 확인하지 못했습니다.");
      const lease = await request<Lease>(token, "/lease", { epoch: consent.epoch });
      if (!current()) { await revoke(lease).catch(() => {}); return; }
      if (lease.template !== POLICY || lease.iterations !== ITERATIONS ||
          !Number.isInteger(lease.seed) || lease.seed < 0 || lease.seed > 0xffffffff ||
          lease.epoch !== consent.epoch) throw new Error("유효하지 않은 테스트 임대입니다.");
      activeLease.current = lease;
      const w = new Worker(new URL("./computeWorker.ts", import.meta.url), { type: "module" });
      worker.current = w;
      setPhase("running"); setMessage("이 화면에서만 짧은 CPU 합성 테스트를 실행하고 있습니다.");
      expiry.current = window.setTimeout(() => { if (current()) stop("테스트 제한시간이 만료되었습니다."); }, 29_000);
      w.onerror = () => { if (current()) stop("로컬 테스트 실행 오류로 테스트를 중단했습니다."); };
      w.onmessage = ({ data }) => {
        if (!current()) { stop("테스트를 중단했습니다."); return; }
        if (!data || typeof data !== "object") { stop("잘못된 테스트 결과로 중단했습니다."); return; }
        if (data.kind === "progress") { setProgress(Math.min(1, Math.max(0, Number(data.progress) || 0))); return; }
        if (data.kind !== "done" || data.iterations !== ITERATIONS ||
            !Number.isInteger(data.result_uint32) || data.result_uint32 < 0 || data.result_uint32 > 0xffffffff ||
            !Number.isInteger(data.elapsed_ms) || data.elapsed_ms < 1 || data.elapsed_ms > 30_000) {
          stop("고정 테스트 결과 형식이 올바르지 않습니다."); return;
        }
        killWorker();
        setProgress(1); setElapsed(data.elapsed_ms); setPhase("verifying");
        setMessage("로컬 서버에서 고정 계산 결과를 검증 중입니다.");
        void request<Submit>(token, "/submit", {
          lease_id: lease.lease_id, epoch: lease.epoch, iterations: data.iterations,
          result_uint32: data.result_uint32, elapsed_ms: data.elapsed_ms,
        }).then((result) => {
          if (!current()) { void revoke(lease).catch(() => {}); return; }
          if (result.status !== "verified") throw new Error("서버 검증에 실패했습니다.");
          activeLease.current = null; inFlight.current = false;
          setStatus((old) => ({
            ...old, consent: false, active_lease: null, cp: result.cp,
            verified_count: result.cp, capacity_tier: result.capacity_tier, compute_bonus: result.compute_bonus,
          }));
          setPhase("complete"); setMessage("결과 검증 완료 · 테스트는 자동 종료되어 OFF입니다.");
          onCapacityRef.current?.();
        }).catch((e: unknown) => {
          if (current()) {
            stop(e instanceof Error ? e.message : "검증에 실패했습니다.");
          }
        });
      };
      w.postMessage({ template: POLICY, seed: lease.seed, iterations: ITERATIONS });
    } catch (e: unknown) {
      if (current()) {
        killWorker(); inFlight.current = false;
        const lease = activeLease.current; activeLease.current = null;
        void revoke(lease).catch(() => {});
        setPhase("error"); setMessage(e instanceof Error ? e.message : "테스트 실행에 실패했습니다.");
      } else void revoke(null).catch(() => {});
    }
  }

  return (
    <section className="cw-compute-panel" aria-labelledby="cw-compute-title">
      <header className="cw-compute-head">
        <div><span className="cw-compute-eyebrow">CAPABILITY LAB / PRIVATE DEMO</span>
          <h2 id="cw-compute-title">컴퓨팅 점수 실험</h2></div>
        <span className={busy && phase !== "stopping" ? "cw-compute-badge active" : "cw-compute-badge"}>
          {busy && phase !== "stopping" ? "TESTING" : "OFF"}
        </span>
      </header>
      <div className="cw-compute-grid">
        <article><small>기기 프로필</small><strong>{platform === "desktop" ? "Desktop" : "Mobile"}</strong><span>공격력 상한 +{cap}%</span></article>
        <article><small>최근 검증 등급</small><strong>{tierName(status.capacity_tier)}</strong><span>게임용 추정 등급</span></article>
        <article><small>공격력 보너스</small><strong className="cw-compute-accent">+{Math.round(status.compute_bonus * 100)}%</strong><span>실제 제공량 아님</span></article>
        <article><small>검증 CP</small><strong>{status.cp}</strong><span>현금 가치 없음</span></article>
      </div>
      <p className="cw-compute-callout">
        1회 선택 실행 · CPU 산술만 · 고객 작업/채굴/GPU 사용 없음.
        앱을 닫거나 다른 화면에 이동할 때 종료합니다. 열/배터리 영향이 있으면 즉시 중단하세요.
        등급은 브라우저가 보고한 시간으로 만든 조작 가능한 데모이며 하드웨어 인증이 아닙니다.
      </p>
      <div className="cw-compute-track" aria-label="테스트 진행률" role="progressbar"
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)}>
        <span style={{ width: `${progress * 100}%` }} />
      </div>
      <p role="status" aria-live="polite" className="cw-compute-status">{message}{elapsed !== null && ` (연산 구간 약 ${elapsed}ms, 미검증 시간)`}</p>
      {!busy && <label className="cw-compute-consent">
        <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} disabled={!ready} />
        1회 고정 CPU 테스트를 명시적으로 실행하는 것에 동의합니다.
      </label>}
      <div className="cw-compute-actions">
        <button type="button" className="cw-compute-start" disabled={!ready || !checked || busy} onClick={() => void start()}>
          {busy ? "테스트 진행 중" : "1회 테스트 시작"}
        </button>
        <button type="button" className="cw-compute-stop" disabled={!busy || phase === "stopping"} onClick={() => stop("직접 중단했습니다. 로컬 연산은 OFF입니다.")}>즉시 중단</button>
      </div>
      <small className="cw-compute-foot">과금 없음 · 백그라운드 실행 없음 · 게임은 연산 동의 없이도 이용 가능</small>
    </section>
  );
}
