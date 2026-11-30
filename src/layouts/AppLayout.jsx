import { useLayoutEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, ClipboardList, Database, FileSearch, LayoutDashboard, LogOut,
  Menu, Moon, Radio, ShieldAlert, Sun, Users, X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { canAnalyze, canManageUsers } from "../utils/permissions";

const THEME_STORAGE_KEY = "disaster-relief-theme";

const navigation = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/incidents", label: "Incidents", icon: ShieldAlert },
  { to: "/resources", label: "Resources", icon: Database },
  { to: "/intelligence", label: "Intelligence Analysis", icon: FileSearch, visible: canAnalyze },
  { to: "/assignments", label: "Assignments", icon: ClipboardList },
  { to: "/ingestion", label: "Ingestion", icon: Radio },
  { to: "/evaluation", label: "Evaluation", icon: Activity },
  { to: "/audit-logs", label: "Audit Logs", icon: ClipboardList, visible: canManageUsers },
  { to: "/users", label: "User Management", icon: Users, visible: canManageUsers },
];

const pageTitles = {
  "/dashboard": "Dashboard",
  "/incidents": "Incident Management",
  "/resources": "Resource Management",
  "/intelligence": "Intelligence Analysis",
  "/assignments": "Assignment Management",
  "/ingestion": "Data Ingestion",
  "/evaluation": "Evaluation",
  "/audit-logs": "Audit Logs",
  "/users": "User Management",
};

export default function AppLayout() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [theme, setTheme] = useState(() => (
    window.localStorage.getItem(THEME_STORAGE_KEY) === "dark" ? "dark" : "light"
  ));
  const location = useLocation();
  const navigate = useNavigate();

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      theme === "dark" ? "#0e1723" : "#f3f6fb",
    );
  }, [theme]);

  function toggleTheme() {
    const nextTheme = theme === "dark" ? "light" : "dark";
    window.localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
    setTheme(nextTheme);
  }

  function signOut() {
    logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-shell">
      {menuOpen && <button className="mobile-backdrop" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><ShieldAlert size={19} aria-hidden="true" /></div>
          <div><strong>Disaster Relief</strong><span>ENGINE</span></div>
          <button className="icon-button mobile-close" onClick={() => setMenuOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </div>
        <nav className="side-nav" aria-label="Main navigation">
          <div className="nav-section-label">OPERATIONS</div>
          {navigation.filter((item) => !item.visible || item.visible(user?.role)).map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} className={({ isActive }) => `nav-link ${isActive ? "nav-link-active" : ""}`} onClick={() => setMenuOpen(false)}>
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-user">
            <div className="avatar">{user?.username?.slice(0, 1).toUpperCase()}</div>
            <div className="sidebar-user-copy"><strong>{user?.username}</strong><span>{user?.role}</span></div>
          </div>
          <button className="nav-link logout-link" onClick={signOut}><LogOut size={17} /><span>Log out</span></button>
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMenuOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <div className="topbar-title">{pageTitles[location.pathname] || "Operations"}</div>
          <div className="topbar-actions">
            <button
              type="button"
              className="theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              aria-pressed={theme === "dark"}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              {theme === "dark" ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
              <span className="sr-only">{theme === "dark" ? "Dark theme enabled" : "Light theme enabled"}</span>
            </button>
            <div className="topbar-user">
              <span>{user?.username}</span><span className="role-pill">{user?.role}</span>
              <button className="topbar-logout" onClick={signOut}><LogOut size={16} /><span>Log out</span></button>
            </div>
          </div>
        </header>
        <main className="main-content"><Outlet /></main>
      </div>
    </div>
  );
}
