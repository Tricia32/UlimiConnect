import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth, useMe } from "../auth/AuthContext";

type IconName = "dashboard" | "truck" | "sprout" | "basket" | "fleet" | "steering" | "key" | "pulse";

const NAV: { to: string; label: string; icon: IconName; adminOnly?: boolean; group: "Daily work" | "Directory" | "System" }[] = [
  { to: "/", label: "Dashboard", icon: "dashboard", group: "Daily work" },
  { to: "/deliveries", label: "Deliveries", icon: "truck", group: "Daily work" },
  { to: "/farmers", label: "Farmers", icon: "sprout", group: "Directory" },
  { to: "/buyers", label: "Buyers", icon: "basket", group: "Directory" },
  { to: "/transporters", label: "Transporters", icon: "fleet", group: "Directory" },
  { to: "/drivers", label: "Drivers", icon: "steering", group: "Directory" },
  { to: "/officers", label: "Officer access", icon: "key", adminOnly: true, group: "System" },
  { to: "/integration-status", label: "What's live", icon: "pulse", group: "System" },
];

const ICON_PATHS: Record<IconName, string> = {
  dashboard: "M4 13h6V4H4zM14 20h6v-9h-6zM14 4v4h6V4zM4 20h6v-4H4z",
  truck: "M3 6h11v9H3zM14 9h4l3 3v3h-7M7 18.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM17 18.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
  sprout: "M12 20v-8M12 12c0-4-3-6-7-6 0 4 3 6 7 6zM12 10c0-3 2.5-5 6-5 0 3.5-2.5 5-6 5zM6 20h12",
  basket: "M4 10h16l-1.6 9H5.6zM8 10l3-6M16 10l-3-6M9 14v2M15 14v2",
  fleet: "M2 7h9v8H2zM11 10h3.5l2.5 2.5V15h-6M5 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM14 18a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM18 9h4M19 12h3",
  steering: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM3.5 10.5l6.6 1M13.9 11.5l6.6-1M12 14v7",
  key: "M8 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM11.5 11H21M18 11v3M15 11v2",
  pulse: "M3 12h4l2-6 4 12 2-6h6",
};

function Icon({ name }: { name: IconName }) {
  return (
    <svg className="nav-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={ICON_PATHS[name]} />
    </svg>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

export default function Layout({ children }: { children: ReactNode }) {
  const me = useMe();
  const { signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const roleLabel = me.access === "admin" ? "System administrator" : `Extension officer${me.user.district ? ` · ${me.user.district}` : ""}`;
  const items = NAV.filter((item) => !item.adminOnly || me.access === "admin");
  const groups = [...new Set(items.map((i) => i.group))];

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className={`shell${open ? " nav-open" : ""}`}>
      <a href="#main" className="skip-link">Skip to content</a>

      <header className="mobilebar">
        <img src="/logo.svg" alt="Ulimi Connect" className="mobilebar-logo" width={134} height={36} />
        <button type="button" className="btn btn-ghost menu-button" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen((v) => !v)}>
          <span className="menu-glyph" aria-hidden="true" />
          Menu
        </button>
      </header>

      <aside className="sidebar">
        <div className="sidebar-brand">
          <img src="/logo-on-dark.svg" alt="Ulimi Connect" className="sidebar-logo" width={170} height={46} />
          <span className="sidebar-eyebrow">Operations</span>
        </div>

        <nav id="main-nav" className="sidenav" aria-label="Main">
          {groups.map((group) => (
            <div key={group} className="nav-group">
              <p className="nav-group-label" aria-hidden="true">{group}</p>
              <ul>
                {items
                  .filter((item) => item.group === group)
                  .map((item) => (
                    <li key={item.to}>
                      <NavLink to={item.to} end={item.to === "/"} onClick={() => setOpen(false)}>
                        <Icon name={item.icon} />
                        <span>{item.label}</span>
                      </NavLink>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="sidebar-user">
          <span className="avatar" aria-hidden="true">{initials(me.user.full_name)}</span>
          <span className="sidebar-user-text">
            <span className="sidebar-user-name">{me.user.full_name}</span>
            <span className="sidebar-user-role">{roleLabel}</span>
          </span>
          <button type="button" className="signout" onClick={() => void signOut()}>Sign out</button>
        </div>
      </aside>
      <div className="scrim" aria-hidden="true" onClick={() => setOpen(false)} />

      <main id="main" className="content" tabIndex={-1} key={location.pathname}>
        {children}
      </main>
    </div>
  );
}
