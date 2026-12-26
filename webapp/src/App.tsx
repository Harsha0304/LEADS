import { FormEvent, ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { LayoutDashboard, Users, KanbanSquare, BellRing, Mic, UsersRound, ShieldCheck, Search, Moon, Sun, LogOut, Menu, Flame, MessageCircle, Trophy, BarChart3, Settings, Clock3, Command, PlugZap, KeyRound, CircleQuestionMark, Building2 } from "lucide-react";
import { api, can, logout, restore, setLogoutHandler, User } from "./api";
import { Avatar, ToastProvider } from "./ui";
import Notifications from "./Notifications";
import CommandPalette, { Cmd } from "./CommandPalette";
import { LocationShare, ShiftWidget, usePresence } from "./Presence";
import Tour from "./Tour";
import { tourSteps } from "./guide";
import Profile from "./pages/Profile";
import Attendance from "./pages/Attendance";
import Pool from "./pages/Pool";
import WhatsApp from "./pages/WhatsApp";
import Leaderboard from "./pages/Leaderboard";
import Reports from "./pages/Reports";
import SettingsPage from "./pages/Settings";
import Integrations from "./pages/Integrations";
import Roles from "./pages/Roles";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Leads from "./pages/Leads";
import LeadDetail from "./pages/LeadDetail";
import FollowUps from "./pages/FollowUps";
import Recordings from "./pages/Recordings";
import Team from "./pages/Team";
import Audit from "./pages/Audit";
import Projects from "./pages/Projects";

function useTheme() {
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  const toggle = () => {
    const n = theme === "dark" ? "light" : "dark";
    setTheme(n); document.documentElement.dataset.theme = n;
    try { localStorage.setItem("theme", n); } catch { /* private mode */ }
  };
  return [theme, toggle] as const;
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [menu, setMenu] = useState(false);
  const [overdue, setOverdue] = useState(0);
  const [pool, setPool] = useState(0);
  const [unreadWa, setUnreadWa] = useState(0);
  const [q, setQ] = useState("");
  const [theme, toggleTheme] = useTheme();
  const nav = useNavigate();
  const loc = useLocation();
  const [cmdk, setCmdk] = useState(false);
  const [tour, setTour] = useState(false);
  const pres = usePresence(!!user);
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setCmdk((o) => !o); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  const signOut = async () => { try { await api("/attendance/clock-out/", { method: "POST" }); } catch { /* offline */ } logout(); setTour(false); setUser(null); };

  useEffect(() => {
    setLogoutHandler(() => { logout(); setTour(false); setUser(null); });
    restore().then(setUser).catch(() => setUser(null)).finally(() => setReady(true));
  }, []);

  // Tutorial: starts by itself the first time a person signs in on this browser, and any time from the ? button or Profile.
  const steps = useMemo(() => (user ? tourSteps(user) : []), [user]);
  const tourKey = user ? `tour_done_${user.id}` : "";
  useEffect(() => {
    if (!tourKey) return;
    let seen = true;
    try { seen = !!localStorage.getItem(tourKey); } catch { /* storage blocked: don't nag */ }
    if (seen) return;
    const t = setTimeout(() => setTour(true), 1200);
    return () => clearTimeout(t);
  }, [tourKey]);
  const closeTour = useCallback(() => {
    setTour(false); setMenu(false);
    try { if (tourKey) localStorage.setItem(tourKey, "1"); } catch { /* private mode */ }
  }, [tourKey]);
  useEffect(() => setMenu(false), [loc.pathname]);
  useEffect(() => {
    if (user) api<{ kpis: { overdue_followups: number; unassigned: number; unread_whatsapp: number } }>("/dashboard/")
      .then((d) => { setOverdue(d.kpis.overdue_followups); setPool(d.kpis.unassigned); setUnreadWa(d.kpis.unread_whatsapp); }).catch(() => {});
  }, [user, loc.pathname]);

  if (!ready) return <div className="login-form" style={{ minHeight: "100vh" }}><div className="skel" style={{ width: 200, height: 14 }} /></div>;
  if (!user) return <ToastProvider><Login onLogin={(u) => { setUser(u); nav("/"); }} /></ToastProvider>;

  const P = (perm: string) => can(user, perm);
  const mgr = P("leads.view_all");
  const assigner = mgr && P("leads.assign"); // New leads is where unassigned leads are given to agents
  const go = (to: string) => () => nav(to);
  const commands: Cmd[] = [
    { id: "p-dash", label: "Dashboard", group: "Go to", run: go("/") }, ...(assigner ? [{ id: "p-pool", label: "New leads (assign)", group: "Go to", run: go("/pool") }] : []),
    { id: "p-profile", label: "My profile, password & feature guide", group: "Go to", run: go("/profile") },
    { id: "p-leads", label: "My leads", group: "Go to", run: go("/leads") }, ...(P("pipeline.board") ? [{ id: "p-board", label: "Pipeline board", group: "Go to", run: go("/leads?view=board") }] : []),
    { id: "p-wa", label: "WhatsApp inbox", group: "Go to", run: go("/whatsapp") }, { id: "p-fu", label: "Follow-ups", group: "Go to", run: go("/followups") },
    { id: "p-rec", label: "Call library", group: "Go to", run: go("/recordings") }, { id: "p-proj", label: "Projects & brochures", group: "Go to", run: go("/projects") }, { id: "p-lb", label: "Leaderboard", group: "Go to", run: go("/leaderboard") },
    ...(P("reports.view") ? [{ id: "p-rep", label: "Team reports", group: "Go to", run: go("/reports") }] : []),
    ...(P("attendance.view") ? [{ id: "p-att", label: "Attendance", group: "Go to", run: go("/attendance") }] : []),
    ...(P("users.manage") ? [{ id: "p-team", label: "Team", group: "Go to", run: go("/team") }] : []),
    ...(P("settings.view") ? [{ id: "p-set", label: "Automation & setup", group: "Go to", run: go("/settings") }] : []),
    ...(P("integrations.manage") ? [{ id: "p-int", label: "Integrations (WhatsApp, S3)", group: "Go to", run: go("/integrations") }, { id: "p-roles", label: "Roles & access", group: "Go to", run: go("/roles") }] : []),
    { id: "a-tour", label: "Start the tutorial", group: "Actions", icon: <CircleQuestionMark size={16} />, run: () => setTour(true) },
    { id: "a-theme", label: "Toggle dark mode", group: "Actions", icon: <Moon size={16} />, run: toggleTheme },
    { id: "a-out", label: "Sign out", group: "Actions", icon: <LogOut size={16} />, run: signOut },
  ];
  const search = (e: FormEvent) => { e.preventDefault(); nav(`/leads?search=${encodeURIComponent(q)}`); };
  const tid = (to: string) => (to === "/" ? "dashboard" : to.startsWith("/leads?view=board") ? "pipeline" : to.slice(1));
  const link = (to: string, icon: ReactNode, label: string, badge?: number) => (
    <NavLink to={to} end={to === "/"} data-tour={`nav-${tid(to)}`} className={({ isActive }) => {
      const board = loc.pathname === "/leads" && loc.search.includes("view=board");
      if (to === "/leads?view=board") return board ? "active" : "";
      if (to === "/leads") return isActive && !board ? "active" : "";
      return isActive ? "active" : "";
    }}>{icon}{label}{!!badge && <span className="badge">{badge}</span>}</NavLink>
  );

  return (
    <ToastProvider>
      <div className="app">
        {menu && <div className="scrim" onClick={() => setMenu(false)} />}
        <aside className={`sidebar ${menu ? "open" : ""}`}>
          <div className="brand"><div className="brand-mark">CS</div><div><b>CS Promoters</b><span>Leads Platform</span></div></div>
          <nav className="nav" aria-label="Main">
            <div className="nav-label">Workspace</div>
            {link("/", <LayoutDashboard size={18} />, "Dashboard")}
            {assigner && link("/pool", <Flame size={18} />, "New leads", pool)}
            {link("/leads", <Users size={18} />, mgr ? "All leads" : "My leads")}
            {P("pipeline.board") && link("/leads?view=board", <KanbanSquare size={18} />, "Pipeline")}
            {(P("whatsapp.send") || P("whatsapp.view_all")) && link("/whatsapp", <MessageCircle size={18} />, "WhatsApp", unreadWa)}
            {link("/followups", <BellRing size={18} />, "Follow-ups", overdue)}
            {link("/recordings", <Mic size={18} />, "Call library")}
            {link("/projects", <Building2 size={18} />, "Projects & brochures")}
            <div className="nav-label">Performance</div>
            {P("leaderboard.view") && link("/leaderboard", <Trophy size={18} />, "Leaderboard")}
            {P("reports.view") && link("/reports", <BarChart3 size={18} />, "Team reports")}
            {(P("attendance.view") || P("users.manage") || P("settings.view") || P("integrations.manage") || P("audit.view")) && <div className="nav-label">Management</div>}
            {P("attendance.view") && link("/attendance", <Clock3 size={18} />, "Attendance")}
            {P("users.manage") && link("/team", <UsersRound size={18} />, "Team")}
            {P("settings.view") && link("/settings", <Settings size={18} />, "Automation & setup")}
            {P("integrations.manage") && link("/integrations", <PlugZap size={18} />, "Integrations")}
            {P("roles.manage") && link("/roles", <KeyRound size={18} />, "Roles & access")}
            {P("audit.view") && link("/audit", <ShieldCheck size={18} />, "Audit log")}
          </nav>
          <div className="side-foot">
            <NavLink to="/profile" className="side-me" data-tour="profile" title="Your profile, tutorial and password" aria-label={`${user.name}, open your profile`}>
              <Avatar name={user.name} />
              <div className="who"><b>{user.name}</b><span>{user.role}</span></div>
            </NavLink>
            <button className="btn ghost icon" style={{ color: "var(--nav-text)" }} title="Sign out" aria-label="Sign out" onClick={signOut}><LogOut size={17} /></button>
          </div>
        </aside>

        <div className="main-col">
          <header className="topbar">
            <button className="btn ghost icon menu-btn" onClick={() => setMenu(true)} aria-label="Open menu"><Menu size={20} /></button>
            <form className="search" onSubmit={search} role="search">
              <Search size={16} /><input placeholder="Search leads by name, phone, city…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search leads" />
            </form>
            <button className="btn secondary sm hide-sm" data-tour="cmdk" onClick={() => setCmdk(true)} aria-label="Open command palette"><Command size={14} /> <span className="kbd">Ctrl K</span></button>
            <div className="grow" />
            <ShiftWidget worked={pres.worked} since={pres.st?.login_at ?? null} />
            <Notifications />
            <button className="btn secondary icon" data-tour="theme" onClick={toggleTheme} aria-label="Toggle dark mode" title="Toggle theme">{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
            <button className="btn secondary icon" data-tour="help" onClick={() => setTour(true)} aria-label="Start the tutorial" title="Tutorial: what is what"><CircleQuestionMark size={17} /></button>
          </header>
          {user.role !== "admin" && <LocationShare active={!!pres.st?.track_location} />}
          <main className="content">
            <Routes>
              <Route path="/" element={<Dashboard user={user} />} />
              <Route path="/leads" element={<Leads user={user} />} />
              <Route path="/leads/:id" element={<LeadDetail user={user} />} />
              {assigner && <Route path="/pool" element={<Pool onAssigned={() => setPool((n) => Math.max(0, n - 1))} />} />}
              <Route path="/profile" element={<Profile user={user} onTour={() => setTour(true)} onSignOut={signOut} />} />
              {(P("whatsapp.send") || P("whatsapp.view_all")) && <Route path="/whatsapp" element={<WhatsApp />} />}
              {P("leaderboard.view") && <Route path="/leaderboard" element={<Leaderboard />} />}
              {P("reports.view") && <Route path="/reports" element={<Reports />} />}
              {P("integrations.manage") && <Route path="/integrations" element={<Integrations />} />}
              {P("roles.manage") && <Route path="/roles" element={<Roles />} />}
              {P("attendance.view") && <Route path="/attendance" element={<Attendance canTrail={P("location.view")} canManage={P("location.manage")} />} />}
              {P("settings.view") && <Route path="/settings" element={<SettingsPage isAdmin={P("settings.manage")} />} />}
              <Route path="/followups" element={<FollowUps user={user} />} />
              <Route path="/projects" element={<Projects user={user} />} />
              <Route path="/recordings" element={<Recordings user={user} />} />
              {P("users.manage") && <Route path="/team" element={<Team isAdmin />} />}
              {P("audit.view") && <Route path="/audit" element={<Audit />} />}
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
        </div>
      </div>
      <CommandPalette open={cmdk} onClose={() => setCmdk(false)} commands={commands} />
      {tour && <Tour steps={steps} onClose={closeTour} setMenu={setMenu} />}
    </ToastProvider>
  );
}
