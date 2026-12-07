import { useEffect, useState } from "react";
import { ApiError, request } from "./api";
import type { en } from "./en";

type Copy = Record<keyof typeof en, string>;
type Status = "running" | "cancelling" | "passed" | "failed" | "cancelled" | "timed_out" | "error" | "recovery_required";
type Run = { id: string; scenario: string; status: Status; created: number };
type Overview = {
  application: { package: string; version_code: number };
  device: { avd_name: string; android_release: string; api_level: string } | null;
  worker: "recovery_required" | "ready" | "busy";
  scenarios: string[];
  runs: Run[];
};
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

export function AndroidRuns({ t, language }: { t: Copy; language: "ar" | "en" }) {
  const [base, setBase] = useState("");
  const [scope, setScope] = useState<{ project_id: string; session_id: string }>();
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
        .then((value: { project_id: string; session_id: string }) => {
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
        setScenario((current) => current || value.scenarios[0] || "");
        setRequestError(undefined);
        if (value.runs.some(({ status }) => active(status))) {
          timer = window.setTimeout(poll, 2000);
        }
      } catch (error) {
        if (!stopped) {
          setData(undefined);
          setReport(undefined);
          setRequestError(error);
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
    {data && scope && <>
      <dl className="android-profile">
        <div><dt>{t.androidProject}</dt><dd><bdi>{scope.project_id}</bdi></dd></div>
        <div><dt>{t.androidApplication}</dt><dd><bdi>{data.application.package}</bdi> · {numbers.format(data.application.version_code)}</dd></div>
        <div><dt>{t.androidDevice}</dt><dd>{data.device ? <bdi>{data.device.avd_name} · Android {data.device.android_release}</bdi> : t.androidUnavailable}</dd></div>
        <div><dt>{t.androidMode}</dt><dd>{t.androidDeterministic}</dd></div>
        <div><dt>{t.androidCost}</dt><dd>{t.unavailable}</dd></div>
      </dl>
      <form className="android-start" onSubmit={(event) => { event.preventDefault(); void act(); }}>
        <label>{t.androidScenario}<select value={scenario} onChange={(event) => setScenario(event.target.value)}>
          {data.scenarios.map((id) => <option key={id} value={id}>{id}</option>)}
        </select></label>
        <button type="submit" className="primary" disabled={pending || !scenario || !data.device || data.worker !== "ready"}>{t.androidStart}</button>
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
