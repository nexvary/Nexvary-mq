import { useEffect, useState } from "react";
import { ApiError, request } from "./api";
import type { en } from "./en";

type Copy = Record<keyof typeof en, string>;
type Status = "running" | "cancelling" | "passed" | "failed" | "cancelled" | "timed_out" | "error" | "recovery_required";
type Run = { id: string; scenario: string; status: Status; created: number };
type DeviceStatus = "checking" | "online" | "unavailable" | "stale";
type Overview = {
  application: { package: string; version_code: number };
  device: { avd_name: string; android_release: string; api_level: string } | null;
  device_status?: DeviceStatus;
  device_checked_at?: number | null;
  worker: "recovery_required" | "ready" | "busy";
  scenarios: string[];
  runs: Run[];
};
type AndroidScope = { project_id: string; session_id: string; max_apk_bytes?: number };
type Report = {
  duration_ms: number;
  inference_requests: number;
  steps: { id: string; status: Status; failure?: string; screenshot?: { path: string } }[];
};

const active = (status: Status) => status === "running" || status === "cancelling";

function errorMessage(error: unknown, t: Copy) {
  if (error instanceof ApiError) {
    if (error.status === 401) return t.sessionExpired;
    if (error.status === 403) return t.androidDenied;
    if (error.status === 409) return t.androidConflict;
    if (error.status === 503) return t.androidUnavailable;
  }
  return t.requestError;
}

function ApkUpload({ base, limit, t, numbers }: {
  base: string; limit: number; t: Copy; numbers: Intl.NumberFormat;
}) {
  const [file, setFile] = useState<File>();
  const [pending, setPending] = useState(false);
  const [digest, setDigest] = useState("");
  const [error, setError] = useState("");
  const sizeInvalid = file !== undefined && (file.size === 0 || file.size > limit);

  async function upload() {
    if (!file || sizeInvalid || pending) return;
    setPending(true);
    setDigest("");
    setError("");
    try {
      const response = await request(`${base}/apk-candidates`, {
        method: "POST",
        headers: { "Content-Type": "application/vnd.android.package-archive" },
        body: file,
      }, 95000);
      const result = await response.json();
      if (result.status !== "staged" || !/^[a-f0-9]{64}$/.test(result.sha256)) {
        throw new Error("Invalid staging receipt");
      }
      setDigest(result.sha256);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 413) setError(t.androidUploadSize);
      else if (reason instanceof ApiError && [415, 422].includes(reason.status)) setError(t.androidUploadInvalid);
      else if (reason instanceof ApiError && reason.status === 507) setError(t.androidUploadFull);
      else setError(errorMessage(reason, t));
    } finally {
      setPending(false);
    }
  }

  return <form className="android-start" onSubmit={(event) => { event.preventDefault(); void upload(); }}>
    <label>{t.androidApkFile}
      <input type="file" accept=".apk,application/vnd.android.package-archive" disabled={pending}
        aria-describedby="android-apk-limit" onChange={(event) => {
          setFile(event.currentTarget.files?.[0]);
          setDigest("");
          setError("");
        }} />
    </label>
    <p id="android-apk-limit">{t.androidUploadLimit.replace("{limit}", numbers.format(limit / 1048576))}</p>
    <button type="submit" disabled={!file || sizeInvalid || pending}>
      {pending ? t.androidUploading : t.androidUpload}
    </button>
    {(sizeInvalid || error) && <p className="notice" role="alert">{sizeInvalid ? t.androidUploadSize : error}</p>}
    {digest && <p role="status">{t.androidUploadStaged} <bdi className="apk-digest">{digest}</bdi></p>}
  </form>;
}

export function AndroidRuns({ t, language }: { t: Copy; language: "ar" | "en" }) {
  const [base, setBase] = useState("");
  const [scope, setScope] = useState<AndroidScope>();
  const [data, setData] = useState<Overview>();
  const [scenario, setScenario] = useState("");
  const [selected, setSelected] = useState("");
  const [report, setReport] = useState<Report>();
  const [requestError, setRequestError] = useState<unknown>();
  const [pending, setPending] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!base) {
      let cancelled = false;
      void request("/api/v1/android/scopes")
        .then((response) => response.json())
        .then((value: AndroidScope) => {
          if (cancelled) return;
          setScope(value);
          setBase(`/api/v1/projects/${encodeURIComponent(value.project_id)}/qa-sessions/${encodeURIComponent(value.session_id)}/android`);
        })
        .catch((error) => { if (!cancelled) setRequestError(error); });
      return () => { cancelled = true; };
    }
    let stopped = false;
    let timer: number | undefined;
    async function poll() {
      try {
        const response = await request(base);
        const value: Overview = await response.json();
        if (stopped) return;
        setData(value);
        setScenario((current) => value.scenarios.includes(current) ? current : value.scenarios[0] || "");
        setRequestError(undefined);
        timer = window.setTimeout(poll, value.runs.some(({ status }) => active(status)) ? 2000 : 5000);
      } catch (error) {
        if (!stopped) {
          setData(undefined);
          setReport(undefined);
          setRequestError(error);
          if (!(error instanceof ApiError && [401, 403].includes(error.status))) {
            timer = window.setTimeout(poll, 5000);
          }
        }
      }
    }
    void poll();
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [base, revision]);

  const run = data?.runs.find(({ id }) => id === selected);
  const runStatus = run?.status;
  useEffect(() => {
    setReport(undefined);
    if (!base || !selected || !runStatus || active(runStatus)) return;
    let cancelled = false;
    void request(`${base}/runs/${selected}`)
      .then((response) => response.json())
      .then((result: Report) => { if (!cancelled) setReport(result); })
      .catch((error) => { if (!cancelled) setRequestError(error); });
    return () => { cancelled = true; };
  }, [base, selected, runStatus]);

  const labels: Record<Status, string> = {
    running: t.androidRunning,
    cancelling: t.androidCancelling,
    passed: t.androidPassed,
    failed: t.androidFailed,
    cancelled: t.androidCancelled,
    timed_out: t.androidTimedOut,
    error: t.requestError,
    recovery_required: t.androidRecovery,
  };

  const deviceLabels: Record<DeviceStatus, string> = {
    checking: t.androidDeviceChecking,
    online: t.androidDeviceOnline,
    unavailable: t.androidDeviceOffline,
    stale: t.androidDeviceStale,
  };
  const deviceStatus = data?.device_status ?? (data?.device ? "online" : "unavailable");
  const numbers = new Intl.NumberFormat(language, { maximumFractionDigits: 1 });
  const dates = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" });

  async function act(cancelId?: string) {
    setPending(true);
    setRequestError(undefined);
    try {
      const response = await request(`${base}/runs${cancelId ? `/${cancelId}/cancel` : ""}`, cancelId
        ? { method: "POST" }
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scenario }) });
      if (!cancelId) {
        const created: { id: string } = await response.json();
        setSelected(created.id);
      }
      setRevision((current) => current + 1);
    } catch (error) {
      setRequestError(error);
    } finally {
      setPending(false);
    }
  }

  return <section className="panel android-runs" aria-labelledby="android-runs">
    <div className="section-heading"><h2 id="android-runs">{t.androidRuns}</h2>
      <button type="button" onClick={() => setRevision((value) => value + 1)}>{t.retry}</button>
    </div>
    {!!requestError && <p className="notice" role="alert">{errorMessage(requestError, t)}</p>}
    {!data && !requestError && <p role="status">{t.loading}</p>}
    {scope?.max_apk_bytes && <ApkUpload base={base} limit={scope.max_apk_bytes} t={t} numbers={numbers} />}
    {data && scope && <>
      <dl className="android-profile">
        <div><dt>{t.androidProject}</dt><dd><bdi>{scope.project_id}</bdi></dd></div>
        <div><dt>{t.androidApplication}</dt><dd><bdi>{data.application.package}</bdi> · {numbers.format(data.application.version_code)}</dd></div>
        <div><dt>{t.androidDevice}</dt><dd>
          {data.device && <><bdi>{data.device.avd_name} · Android {data.device.android_release}</bdi><br /></>}
          {deviceLabels[deviceStatus]}
          {data.device_checked_at != null && <> · {t.androidLastProbe}{" "}
            <time dateTime={new Date(data.device_checked_at * 1000).toISOString()}>
              {dates.format(data.device_checked_at * 1000)}
            </time>
          </>}
        </dd></div>
        <div><dt>{t.androidMode}</dt><dd>{t.androidDeterministic}</dd></div>
        <div><dt>{t.androidCost}</dt><dd>{t.unavailable}</dd></div>
      </dl>
      <form className="android-start" onSubmit={(event) => { event.preventDefault(); void act(); }}>
        <label>{t.androidScenario}<select value={scenario} onChange={(event) => setScenario(event.target.value)}>
          {data.scenarios.map((id) => <option key={id} value={id}>{id}</option>)}
        </select></label>
        <button type="submit" className="primary" disabled={pending || !scenario || deviceStatus !== "online" || !data.device || data.worker !== "ready"}>{t.androidStart}</button>
      </form>
      {data.worker === "recovery_required" && <p role="status">{t.androidRecovery}</p>}
      {data.runs.length === 0 && <p>{t.androidEmpty}</p>}
      <ul className="android-history" aria-label={t.androidHistory}>
        {data.runs.map((item) => <li key={item.id}>
          <button type="button" aria-pressed={selected === item.id} onClick={() => setSelected(item.id)}>
            <bdi>{item.scenario}</bdi> · {labels[item.status]}
          </button>
          <time dateTime={new Date(item.created * 1000).toISOString()}>{dates.format(item.created * 1000)}</time>
          {item.status === "running" && <button type="button" disabled={pending} onClick={() => void act(item.id)}>{t.androidCancel}</button>}
        </li>)}
      </ul>
      {run && <div className="android-detail" aria-live="polite">
        <h3><bdi>{run.scenario}</bdi> · {labels[run.status]}</h3>
        {report && <>
          <p>{t.androidDuration} {numbers.format(report.duration_ms / 1000)} · {t.androidInference} {numbers.format(report.inference_requests)}</p>
          <div className="android-exports">
            <a className="button" href={`${base}/runs/${run.id}/report.json`}>{t.androidExport}</a>
            <a className="button" href={`${base}/runs/${run.id}/report.html?locale=${language}`}>{t.androidExportHtml}</a>
            <a className="button" href={`${base}/runs/${run.id}/report.md?locale=${language}`}>{t.androidExportMarkdown}</a>
          </div>
          <ol className="android-steps">
            {report.steps.map((step) => <li key={step.id}>
              <bdi>{step.id}</bdi> · {labels[step.status]}
              {step.failure === "unexpected_text" && <p>{t.androidTextMismatch}</p>}
              {step.screenshot && <details><summary>{t.androidEvidence}</summary>
                <img loading="lazy" src={`${base}/runs/${run.id}/evidence/${encodeURIComponent(step.screenshot.path)}`} alt={t.androidEvidence} />
              </details>}
            </li>)}
          </ol>
        </>}
      </div>}
    </>}
  </section>;
}
