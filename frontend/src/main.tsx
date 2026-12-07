import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Apps24Color } from "@fluentui/react-icons/headless/svg/apps";
import { ArrowClockwise20Regular } from "@fluentui/react-icons/headless/svg/arrow-clockwise";
import { ArrowUpRight20Regular } from "@fluentui/react-icons/headless/svg/arrow-up-right";
import { Board24Color } from "@fluentui/react-icons/headless/svg/board";
import { Building24Color } from "@fluentui/react-icons/headless/svg/building";
import { Code24Color } from "@fluentui/react-icons/headless/svg/code";
import { Globe24Color } from "@fluentui/react-icons/headless/svg/globe";
import { Laptop24Color } from "@fluentui/react-icons/headless/svg/laptop";
import { Lightbulb24Color } from "@fluentui/react-icons/headless/svg/lightbulb";
import { LockClosed24Color } from "@fluentui/react-icons/headless/svg/lock-closed";
import { Mail24Color } from "@fluentui/react-icons/headless/svg/mail";
import { Phone24Color } from "@fluentui/react-icons/headless/svg/phone";
import { Settings24Color } from "@fluentui/react-icons/headless/svg/settings";
import { Shield24Color } from "@fluentui/react-icons/headless/svg/shield";
import { AndroidRuns } from "./android";
import { ApiError, getRuntime, request } from "./api";
import type { Runtime } from "./api";
import { ar } from "./ar";
import { en } from "./en";
import { brand } from "./brand";
import { version as frontendVersion } from "../package.json";
import companySeal from "./assets/nexvary-seal.webp";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "@fontsource/ibm-plex-sans-arabic/700.css";
import "@fluentui/react-icons/headless/styles.css";
import "./styles.css";

type Copy = Record<keyof typeof en, string>;
type Language = "en" | "ar";
type Theme = "light" | "dark" | "system";
type Connection = { state: "loading" | "failed" } | { state: "ready"; value: Runtime; checked: Date };
type Session = "checking" | "guest" | "operator" | "android" | "error";

async function sessionRole(): Promise<"operator" | "android"> {
  const response = await request("/api/session");
  const { role } = await response.json();
  if (role !== "operator" && role !== "android") throw new Error("Invalid session role");
  return role;
}

const pages = [
  { path: "/", key: "dashboard", Icon: Board24Color },
  { path: "/settings", key: "settings", Icon: Settings24Color },
  { path: "/about/system", key: "system", Icon: Laptop24Color },
  { path: "/about/developer", key: "developer", Icon: Building24Color },
] as const;
type Page = (typeof pages)[number];

function preference<T extends string>(key: string, choices: readonly T[], fallback: T): T {
  try {
    return choices.find((value) => value === localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}

function savePreference(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Preferences still apply to the current page when browser storage is disabled.
  }
}

function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) {
  return <span className="badge" data-tone={tone}>{children}</span>;
}

function Status({ connection, t }: { connection: Connection; t: Copy }) {
  if (connection.state === "ready") return <Badge tone="good">{t.connected}</Badge>;
  if (connection.state === "failed") return <Badge tone="bad">{t.offline}</Badge>;
  return <Badge>{t.loading}</Badge>;
}

function App() {
  const [language, setLanguage] = useState(() => preference<Language>("nexvary-language", ["en", "ar"], "en"));
  const [theme, setTheme] = useState(() => preference<Theme>("nexvary-theme", ["light", "dark", "system"], "system"));
  const [connection, setConnection] = useState<Connection>({ state: "loading" });
  const [session, setSession] = useState<Session>("checking");
  const t = language === "ar" ? ar : en;
  const page = pages.find(({ path }) => path === location.pathname) ?? pages[0];

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.title = `${t[page.key]} · ${brand.product}`;
    savePreference("nexvary-language", language);
  }, [language, page.key, t]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    savePreference("nexvary-theme", theme);
  }, [theme]);

  async function refresh() {
    setConnection({ state: "loading" });
    setSession("checking");
    let value: Runtime;
    try {
      value = await getRuntime();
    } catch {
      setConnection({ state: "failed" });
      setSession("error");
      return;
    }
    setConnection({ state: "ready", value, checked: new Date() });
    if (value.operator_access === "unavailable") {
      setSession("guest");
      return;
    }
    try {
      setSession(await sessionRole());
    } catch (error) {
      setSession(error instanceof ApiError && error.status === 401 ? "guest" : "error");
    }
  }

  useEffect(() => { void refresh(); }, []);

  return (
    <div className="app">
      <a className="skip" href="#content">{t.skip}</a>
      <aside className="rail">
        <a className="brand" href="/"><span className="brand-icon"><Apps24Color aria-hidden /></span><bdi>{brand.product}</bdi></a>
        <nav aria-label={t.navigation}>
          <NavGroup title={t.workspace} entries={pages.slice(0, 2)} current={page} t={t} />
          <NavGroup title={t.information} entries={pages.slice(2)} current={page} t={t} />
        </nav>
        <div className="rail-footer"><bdi>{brand.company}</bdi></div>
      </aside>
      <div className="workspace">
        <header className="top">
          <span className="breadcrumb">{t.workspace}<span aria-hidden> / </span><strong>{t[page.key]}</strong></span>
          <div className="header-actions">
            <button type="button" onClick={() => setLanguage(language === "en" ? "ar" : "en")} lang={language === "en" ? "ar" : "en"}>
              {language === "en" ? t.arabic : t.english}
            </button>
            <div aria-live="polite"><Status connection={connection} t={t} /></div>
          </div>
        </header>
        <main id="content" tabIndex={-1}>
          {page.key === "dashboard" && <Dashboard t={t} connection={connection} session={session} refresh={refresh} language={language} />}
          {page.key === "settings" && <Settings {...{ t, language, setLanguage, theme, setTheme, connection, session, setSession }} />}
          {page.key === "developer" && <Developer t={t} />}
          {page.key === "system" && <System t={t} connection={connection} session={session} />}
        </main>
      </div>
    </div>
  );
}

function NavGroup({ title, entries, current, t }: { title: string; entries: readonly Page[]; current: Page; t: Copy }) {
  return <div className="nav-group"><p>{title}</p>{entries.map(({ path, key, Icon }) =>
    <a key={path} href={path} aria-current={current.path === path ? "page" : undefined}>
      <Icon aria-hidden /><span>{t[key]}</span>
    </a>
  )}</div>;
}

function Heading({ title, intro }: { title: string; intro: string }) {
  return <div className="page-heading"><h1>{title}</h1><p>{intro}</p></div>;
}

function Dashboard({ t, connection, session, refresh, language }: {
  t: Copy; connection: Connection; session: Session; refresh: () => void; language: Language;
}) {
  if (session === "android") return <>
    <Heading title={t.overview} intro={t.dashboardIntro} />
    <AndroidRuns t={t} language={language} />
  </>;
  const access = connection.state !== "ready" ? t.unknown :
    connection.value.operator_access === "unavailable" ? t.notConfigured :
      session === "operator" ? t.signedIn : t.configured;
  return <>
    <div className="hero">
      <div><Heading title={t.overview} intro={t.dashboardIntro} /><a className="button primary" href="/about/system">{t.viewSystem}<ArrowUpRight20Regular aria-hidden /></a></div>
      <div className="hero-mark" aria-hidden><Board24Color /></div>
    </div>
    <div className="section-heading"><h2>{t.runtime}</h2>
      <button type="button" disabled={connection.state === "loading" || session === "checking"} onClick={refresh}><ArrowClockwise20Regular aria-hidden />{t.retry}</button>
    </div>
    {connection.state === "failed" && <p className="notice" role="alert">{t.connectionError}</p>}
    <div className="card-grid">
      <article className="panel metric"><Code24Color aria-hidden /><h3>{t.apiCard}</h3><p>{t.apiDescription}</p><Status connection={connection} t={t} /></article>
      <article className="panel metric"><Shield24Color aria-hidden /><h3>{t.accessCard}</h3><p>{t.accessDescription}</p><Badge>{access}</Badge></article>
      <article className="panel metric"><Phone24Color aria-hidden /><h3>{t.deviceCard}</h3><p>{t.deviceDescription}</p><Badge>{t.planned}</Badge></article>
    </div>
    {connection.state === "ready" && <p className="checked">{t.lastChecked} <time dateTime={connection.checked.toISOString()}>
      {new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" }).format(connection.checked)}
    </time></p>}
    <section className="panel roadmap"><Lightbulb24Color aria-hidden /><div><p className="eyebrow">{t.next}</p><h2>{t.nextTitle}</h2><p>{t.nextDescription}</p></div></section>
  </>;
}

function Settings({ t, language, setLanguage, theme, setTheme, connection, session, setSession }: {
  t: Copy; language: Language; setLanguage: (value: Language) => void;
  theme: Theme; setTheme: (value: Theme) => void;
  connection: Connection; session: Session; setSession: (value: Session) => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<"invalid" | "limited" | "requestError">();
  const configured = connection.state === "ready" && connection.value.operator_access === "configured";
  const signedIn = session === "operator" || session === "android";

  async function changeSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("token");
    form.reset();
    setPending(true);
    setError(undefined);
    try {
      if (signedIn) {
        await request("/api/session", { method: "DELETE" });
        setSession("guest");
      } else {
        await request("/api/session", { method: "POST", headers: { Authorization: `Bearer ${token}` } });
        setSession(await sessionRole());
      }
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 401 ? "invalid" :
        failure instanceof ApiError && failure.status === 429 ? "limited" : "requestError");
    } finally {
      setPending(false);
    }
  }

  return <>
    <Heading title={t.settings} intro={t.settingsIntro} />
    <section className="panel detail"><div className="panel-title"><Settings24Color aria-hidden /><h2>{t.appearance}</h2></div>
      <p>{t.preferences}</p>
      <div className="preferences">
        <label>{t.language}<select value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
          <option value="en" lang="en">{t.english}</option><option value="ar" lang="ar">{t.arabic}</option>
        </select></label>
        <label>{t.theme}<select value={theme} onChange={(event) => setTheme(event.target.value as Theme)}>
          <option value="system">{t.systemTheme}</option><option value="light">{t.light}</option><option value="dark">{t.dark}</option>
        </select></label>
      </div>
    </section>
    <section className="panel detail"><div className="panel-title"><LockClosed24Color aria-hidden /><h2>{t.account}</h2></div>
      <div aria-live="polite">
        {connection.state === "loading" || session === "checking" ? <p>{t.checkingSession}</p> :
          connection.state === "failed" ? <p>{t.accessUnknown}</p> :
            !configured ? <p>{t.accessUnavailable}</p> :
              signedIn ? <p><Badge tone="good">{t.signedIn}</Badge></p> : <p>{t.accountHelp}</p>}
      </div>
      {configured && session !== "checking" && <form onSubmit={changeSession}>
        {!signedIn && <label>{t.token}<input name="token" type="password" autoComplete="current-password" dir="ltr" required maxLength={128} /></label>}
        <button className="primary" disabled={pending}>
          {signedIn ? (pending ? t.signingOut : t.signOut) : (pending ? t.signingIn : t.signIn)}
        </button>
        {error && <p className="notice" role="alert">{t[error]}</p>}
      </form>}
    </section>
  </>;
}

function Developer({ t }: { t: Copy }) {
  const links = [
    { key: "website", value: brand.website, href: brand.website, Icon: Globe24Color },
    { key: "github", value: brand.github, href: brand.github, Icon: Code24Color },
    { key: "email", value: brand.email, href: `mailto:${brand.email}`, Icon: Mail24Color },
    { key: "developerEmail", value: brand.developerEmail, href: `mailto:${brand.developerEmail}`, Icon: Mail24Color },
    { key: "privacy", value: brand.privacy, href: brand.privacy, Icon: Shield24Color },
    { key: "terms", value: brand.terms, href: brand.terms, Icon: Globe24Color },
  ] as const;
  return <>
    <Heading title={t.developer} intro={t.developerIntro} />
    <section className="panel detail"><div className="panel-title"><img className="company-seal" src={companySeal} alt="" width="52" height="52" /><h2><bdi>{brand.company}</bdi></h2></div><p>{t.developerDescription}</p></section>
    <section className="panel detail"><h2>{t.officialLinks}</h2><ul className="company-links">{links.map(({ key, value, href, Icon }) =>
      <li key={key}><a href={href}><Icon aria-hidden /><span>{t[key]}<small><bdi dir="ltr">{value}</bdi></small></span><ArrowUpRight20Regular aria-hidden /></a></li>
    )}</ul></section>
  </>;
}

function System({ t, connection, session }: { t: Copy; connection: Connection; session: Session }) {
  const [storage, setStorage] = useState<"loading" | "memory" | "expired" | "error">("loading");
  useEffect(() => {
    if (session !== "operator") return;
    let active = true;
    request("/api/operator/runtime").then(async (response) => {
      const data = await response.json();
      if (active) setStorage(data.storage === "memory" ? "memory" : "error");
    }).catch((error) => {
      if (active) setStorage(error instanceof ApiError && error.status === 401 ? "expired" : "error");
    });
    return () => { active = false; };
  }, [session]);
  const storageLabel = { loading: t.checkingSession, memory: t.memory, expired: t.sessionExpired, error: t.requestError };
  return <>
    <Heading title={t.system} intro={t.systemIntro} />
    <section className="panel detail"><div className="panel-title"><Laptop24Color aria-hidden /><h2><bdi>{brand.product}</bdi></h2></div>
      <dl>
        <div><dt>{t.webVersion}</dt><dd><bdi>{frontendVersion}</bdi></dd></div>
        <div><dt>{t.version}</dt><dd><bdi>{connection.state === "ready" ? connection.value.version : t.unavailable}</bdi></dd></div>
        <div><dt>{t.apiStatus}</dt><dd><Status connection={connection} t={t} /></dd></div>
        <div><dt>{t.architecture}</dt><dd>{t.architectureValue}</dd></div>
        <div><dt>{t.implemented}</dt><dd>{session === "android" ? t.androidSystemFeatures : t.implementedValue}</dd></div>
        <div><dt>{t.limitations}</dt><dd>{session === "android" ? t.androidSystemLimits : t.limitationsValue}</dd></div>
        <div><dt>{t.sessionStorage}</dt><dd aria-live="polite">{
          connection.state === "failed" ? t.unavailable :
            session === "operator" ? storageLabel[storage] :
              session === "checking" ? t.checkingSession :
                session === "error" ? t.requestError : t.protected
        }</dd></div>
      </dl>
      <div className="links"><a href={brand.documentation}>{t.documentation}</a><a href={brand.license}>{t.license}</a></div>
    </section>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
