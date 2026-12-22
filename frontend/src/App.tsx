import { BarChart3, BookA, Database, FileText, Search } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";

import { api } from "./api/client";
import { ToastProvider } from "./components/ui";
import { formatInt } from "./lib/format";
import { useHashRoute } from "./lib/hooks";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { DictionaryPage } from "./pages/DictionaryPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { IndexPage } from "./pages/IndexPage";
import { SearchPage } from "./pages/SearchPage";

const NAV = [
  { path: "/search", label: "Поиск", icon: Search },
  { path: "/documents", label: "Документы", icon: FileText },
  { path: "/dictionary", label: "Словари", icon: BookA },
  { path: "/index", label: "Индекс", icon: Database },
  { path: "/analytics", label: "Аналитика", icon: BarChart3 },
];

type Health = Awaited<ReturnType<typeof api.health>>;

export function App() {
  const [username, setUsername] = useState<string | null>(() => localStorage.getItem("morphosearch_user"));
  const [authChecked, setAuthChecked] = useState(false);
  const [loginUsername, setLoginUsername] = useState("Masha");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [path, params, navigate] = useHashRoute();
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);

  const refreshHealth = useCallback(() => {
    api.health().then((h) => { setHealth(h); setOffline(false); }).catch(() => setOffline(true));
  }, []);

  useEffect(() => {
    const token = localStorage.getItem("morphosearch_auth");
    if (!token) {
      setAuthChecked(true);
      return;
    }
    api.me()
      .then((session) => setUsername(session.username))
      .catch(() => {
        localStorage.removeItem("morphosearch_auth");
        localStorage.removeItem("morphosearch_user");
        setUsername(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    if (!username) return;
    refreshHealth();
    const timer = window.setInterval(refreshHealth, health?.active_jobs.length ? 2000 : 15000);
    return () => window.clearInterval(timer);
  }, [refreshHealth, health?.active_jobs.length, username]);

  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLoggingIn(true);
    setLoginError("");
    try {
      const session = await api.login(loginUsername, loginPassword);
      localStorage.setItem("morphosearch_auth", session.token);
      localStorage.setItem("morphosearch_user", session.username);
      setUsername(session.username);
      setLoginPassword("");
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Не удалось войти");
    } finally {
      setLoggingIn(false);
    }
  };

  const logout = async () => {
    try {
      await api.logout();
    } finally {
      localStorage.removeItem("morphosearch_auth");
      localStorage.removeItem("morphosearch_user");
      setUsername(null);
    }
  };

  if (!authChecked) {
    return <div className="auth-screen"><div className="spinner" /></div>;
  }

  if (!username) {
    return (
      <main className="auth-screen">
        <form className="auth-card" onSubmit={login}>
          <svg className="auth-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect x="1" y="1" width="30" height="30" rx="7" fill="#245B78" />
            <path d="M8 22V10l5.5 7.5L19 10v6" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="21.5" cy="20.5" r="3.6" fill="none" stroke="#F2C46D" strokeWidth="2.2" />
            <path d="M24.2 23.2l2.6 2.6" stroke="#F2C46D" strokeWidth="2.2" strokeLinecap="round" />
          </svg>
          <h1>Вход в MorphoSearch</h1>
          <p className="muted">Выберите учётную запись и введите пароль.</p>
          <label>
            Пользователь
            <select className="input" value={loginUsername} onChange={(event) => setLoginUsername(event.target.value)} disabled={loggingIn}>
              <option>Masha</option>
              <option>Alisa</option>
              <option>Dasha</option>
            </select>
          </label>
          <label>
            Пароль
            <input className="input" type="password" value={loginPassword} onChange={(event) => setLoginPassword(event.target.value)} autoComplete="current-password" disabled={loggingIn} required />
          </label>
          {loginError && <div className="form-error" role="alert">{loginError}</div>}
          <button className="button primary auth-submit" type="submit" disabled={loggingIn}>
            {loggingIn ? <span className="spinner" /> : "Войти"}
          </button>
        </form>
      </main>
    );
  }

  const section = NAV.find((n) => path.startsWith(n.path))?.path ?? "/search";
  const seeding = health?.active_jobs.find((j) => j.kind === "seed");

  return (
    <ToastProvider>
      <a className="skip-link" href="#main">К содержимому</a>
      <header className="topbar">
        <a className="brand" href="#/search" aria-label="MorphoSearch — на главную">
          <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect x="1" y="1" width="30" height="30" rx="7" fill="#245B78" />
            <path d="M8 22V10l5.5 7.5L19 10v6" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="21.5" cy="20.5" r="3.6" fill="none" stroke="#F2C46D" strokeWidth="2.2" />
            <path d="M24.2 23.2l2.6 2.6" stroke="#F2C46D" strokeWidth="2.2" strokeLinecap="round" />
          </svg>
          <span className="brand-name">Morpho<span>Search</span></span>
        </a>
        <nav className="nav" aria-label="Разделы">
          {NAV.map(({ path: target, label, icon: Icon }) => (
            <a key={target} href={`#${target}`} className={section === target ? "nav-link active" : "nav-link"} aria-current={section === target ? "page" : undefined}>
              <Icon size={16} aria-hidden="true" />
              {label}
            </a>
          ))}
        </nav>
        <div className="topbar-status" aria-live="polite">
          {offline && <span className="status status-error"><span className="status-dot" />Сервер недоступен</span>}
          {!offline && seeding && <span className="status status-indexing"><span className="status-dot" />Загрузка коллекции {seeding.done}/{seeding.total}</span>}
          {!offline && !seeding && health && <span className="muted">{formatInt(health.documents)} документов</span>}
          <span className="auth-user">{username}</span>
          <button className="link-button" type="button" onClick={logout}>Выйти</button>
        </div>
      </header>
      <main id="main" className="main">
        {section === "/search" && <SearchPage key={seeding ? "seeding" : "ready"} params={params} navigate={navigate} />}
        {section === "/documents" && <DocumentsPage onChanged={refreshHealth} />}
        {section === "/dictionary" && <DictionaryPage onChanged={refreshHealth} />}
        {section === "/index" && <IndexPage onChanged={refreshHealth} />}
        {section === "/analytics" && (
          <AnalyticsPage
            tab={(params.get("tab") as "quality" | "performance" | "history") ?? "quality"}
            onTab={(tab) => navigate("/analytics", new URLSearchParams({ tab }))}
            navigate={navigate}
          />
        )}
      </main>
    </ToastProvider>
  );
}
