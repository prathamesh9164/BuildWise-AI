import {
  BarChart3,
  BookOpen,
  FileSpreadsheet,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  SearchCheck,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard:read" },
  {
    to: "/analyze",
    label: "New Procurement Analysis",
    icon: SearchCheck,
    perm: "procurement:analyze",
  },
  {
    to: "/quotations",
    label: "Quotation Documents",
    icon: FileSpreadsheet,
    perm: "quotations:upload_own",
  },
  { to: "/vendors", label: "Vendor Comparison", icon: BarChart3, perm: "tools:read" },
  { to: "/policies", label: "Policy Search", icon: BookOpen, perm: "policies:read" },
  { to: "/history", label: "Analysis History", icon: History, perm: "dashboard:read" },
];

export function AppLayout({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout, hasPermission } = useAuth();

  const visibleItems = NAV_ITEMS.filter((item) => hasPermission(item.perm));

  const navContent = (
    <nav className="flex flex-1 flex-col justify-between px-3 py-4" aria-label="Primary Navigation">
      <div className="flex flex-col gap-1">
        {visibleItems.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                isActive
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </div>

      {user && (
        <div className="mt-6 border-t border-slate-200 pt-4 px-2 space-y-2">
          <div>
            <p className="text-xs font-semibold text-slate-900 truncate">
              {user.full_name}
            </p>
            <p className="text-[11px] text-slate-500 truncate">{user.email}</p>
            <span className="mt-1 inline-block rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-700">
              {user.role.replace("_", " ")}
            </span>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="flex w-full items-center gap-2 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      )}
    </nav>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 md:flex">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white md:flex md:flex-col">
        <div className="border-b border-slate-200 px-5 py-4">
          <p className="text-base font-bold tracking-tight text-slate-900">
            BuildWise AI
          </p>
          <p className="text-xs text-slate-500">
            Procurement Intelligence
          </p>
        </div>
        {navContent}
      </aside>

      {/* Mobile Header + Drawer */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
          <div>
            <p className="text-sm font-bold text-slate-900">BuildWise AI</p>
            <p className="text-xs text-slate-500">Procurement Intelligence</p>
          </div>
          <button
            type="button"
            aria-label="Toggle navigation menu"
            onClick={() => setMobileOpen((prev) => !prev)}
            className="rounded-md border border-slate-200 p-2 text-slate-700 hover:bg-slate-100"
          >
            {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </header>

        {mobileOpen && (
          <div className="border-b border-slate-200 bg-white md:hidden">
            {navContent}
          </div>
        )}

        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
  );
}
