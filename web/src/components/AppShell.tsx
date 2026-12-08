"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Bell,
  CalendarClock,
  ChevronDown,
  ChevronRight,
  Download,
  FileSpreadsheet,
  FileUp,
  HelpCircle,
  History,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  MessageSquare,
  Moon,
  Phone,
  PhoneCall,
  Settings,
  Smartphone,
  Sun,
  Users,
  Wifi,
  X,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch } from "@/lib/api";
import { BulkUploadModal } from "@/components/modals/BulkUploadModal";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
  adminOnly?: boolean;
  phaseTag?: string;
}

export function AppShell({
  children,
  onImportCompleted,
}: {
  children: React.ReactNode;
  onImportCompleted?: () => void;
}) {
  const { user, darkMode, toggleDarkMode, sidebarCounts, refreshCounts, logout } = useAuth();
  const pathname = usePathname();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifs, setNotifs] = useState<any[]>([]);
  const [unreadNotifs, setUnreadNotifs] = useState(0);
  const [telephonyOpen, setTelephonyOpen] = useState(true);
  const [whatsappOpen, setWhatsappOpen] = useState(true);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const loadNotifications = async () => {
    try {
      const res = await apiFetch("/notifications");
      setNotifs(res.items || []);
      setUnreadNotifs(res.unread_count || 0);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (user) {
      loadNotifications();
    }
  }, [user]);

  const markAllRead = async () => {
    await apiFetch("/notifications/read-all", { method: "POST" });
    loadNotifications();
  };

  if (!user) return <>{children}</>;

  const isAdminOrMgr = user.role === "ADMIN" || user.role === "MANAGER";

  const mainNav: NavItem[] = [
    { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
    { label: "Leads", href: "/leads", icon: Users, badge: sidebarCounts.leads },
    {
      label: "Follow-ups",
      href: "/followups",
      icon: CalendarClock,
      badge: sidebarCounts.followups,
    },
  ];

  const telephonyNav: NavItem[] = [
    { label: "Dialer", href: "/dialer", icon: PhoneCall },
    { label: "Call History", href: "/calls", icon: History },
  ];

  const whatsappNav: NavItem[] = [
    {
      label: "Inbox (WhatsApp)",
      href: "/inbox",
      icon: MessageSquare,
      badge: sidebarCounts.inbox_unread,
    },
    { label: "Templates", href: "/templates", icon: FileSpreadsheet },
    { label: "Campaigns / Broadcast", href: "/campaigns", icon: Megaphone },
  ];

  const adminNav: NavItem[] = [
    { label: "Reports", href: "/reports", icon: BarChart3 },
    { label: "Employees", href: "/employees", icon: Users, adminOnly: true },
    { label: "Import History", href: "/imports", icon: FileUp },
    { label: "Settings / API", href: "/settings", icon: Settings, adminOnly: true },
  ];

  const renderNavLink = (item: NavItem) => {
    if (item.adminOnly && !isAdminOrMgr) return null;
    const active = pathname === item.href || pathname.startsWith(item.href + "/");
    const Icon = item.icon;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={() => setMobileMenuOpen(false)}
        className={`flex items-center justify-between px-3 py-2.5 rounded-xl text-sm font-medium transition ${
          active
            ? "bg-[#2563EB] text-white shadow-sm"
            : "text-slate-300 hover:bg-slate-800/80 hover:text-white"
        }`}
      >
        <span className="flex items-center gap-2.5 truncate">
          <Icon className="w-4 h-4 shrink-0" />
          <span className="truncate">{item.label}</span>
        </span>
        <span className="flex items-center gap-1.5">
          {item.phaseTag && (
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
              {item.phaseTag}
            </span>
          )}
          {typeof item.badge === "number" && item.badge > 0 && (
            <span
              className={`px-2 py-0.5 text-[11px] rounded-full font-semibold ${
                active ? "bg-white/20 text-white" : "bg-blue-600/30 text-blue-200"
              }`}
            >
              {item.badge}
            </span>
          )}
        </span>
      </Link>
    );
  };

  return (
    <div className="min-h-screen flex bg-[#E9EFF6] dark:bg-[#0B1120]">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/60 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Left Navy Sidebar (Desktop fixed, Mobile slide-over drawer) */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 shrink-0 bg-[#0F172A] dark:bg-[#090F1E] text-white flex flex-col justify-between border-r border-slate-800 transform transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="p-4 space-y-5 overflow-y-auto">
          <div className="flex items-center justify-between px-2 py-1">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-[#2563EB] flex items-center justify-center shadow">
                <Phone className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="font-bold text-sm tracking-tight">PulseDesk CRM</div>
                <div className="text-[11px] text-blue-300 truncate max-w-[135px]">
                  {user.company_name || "CRM Workspace"}
                </div>
              </div>
            </div>
            <button
              onClick={() => setMobileMenuOpen(false)}
              className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <nav className="space-y-1">{mainNav.map(renderNavLink)}</nav>

          <>
              {/* Collapsible Telecalling group */}
              <div>
                <button
                  onClick={() => setTelephonyOpen(!telephonyOpen)}
                  className="w-full flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-200"
                >
                  <span>Telecalling</span>
                  {telephonyOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                </button>
                {telephonyOpen && <div className="mt-1 space-y-1">{telephonyNav.map(renderNavLink)}</div>}
              </div>

              {/* Collapsible WhatsApp group */}
              <div>
                <button
                  onClick={() => setWhatsappOpen(!whatsappOpen)}
                  className="w-full flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-200"
                >
                  <span>WhatsApp Cloud</span>
                  {whatsappOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                </button>
                {whatsappOpen && <div className="mt-1 space-y-1">{whatsappNav.map(renderNavLink)}</div>}
              </div>

              <div className="pt-1 border-t border-slate-800 space-y-1">
                {adminNav.map(renderNavLink)}
              </div>
          </>
        </div>

        <div className="p-3 border-t border-slate-800 space-y-2">
          <Link
            href="/download-app"
            onClick={() => setMobileMenuOpen(false)}
            className="w-full px-3 py-2 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/30 text-blue-200 text-xs font-semibold flex items-center justify-between transition"
          >
            <span className="flex items-center gap-2">
              <Smartphone className="w-4 h-4 text-blue-400" /> Install Mobile App
            </span>
            <Download className="w-3.5 h-3.5" />
          </Link>
          <div className="px-1 flex items-center justify-between text-[11px] text-slate-400">
            <span className="flex items-center gap-1.5">
              <HelpCircle className="w-3.5 h-3.5" /> Help
            </span>
            <span>v1.2 Mobile Ready</span>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Header (Deep Navy native bar on mobile, crisp light/dark on desktop) */}
        <header className="h-14 sm:h-16 bg-[#0F172A] text-white border-b border-slate-800 lg:bg-white lg:text-slate-900 lg:border-slate-200 lg:dark:bg-[#11192C] lg:dark:text-slate-100 lg:dark:border-slate-800/80 px-3 sm:px-6 flex items-center justify-between shrink-0 gap-2">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <button
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open menu"
              className="lg:hidden p-2 rounded-xl hover:bg-slate-800 text-slate-200 shrink-0"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-sm font-bold text-white lg:text-slate-800 lg:dark:text-slate-100 truncate">
              {user.company_name || "Platform Console"}
            </h1>
            <span className="hidden sm:inline-flex text-[11px] sm:text-xs px-2.5 py-0.5 rounded-full bg-blue-500/20 text-blue-200 border border-blue-400/30 lg:bg-blue-50 lg:dark:bg-blue-500/15 lg:text-blue-700 lg:dark:text-blue-300 lg:border-blue-200/60 lg:dark:border-blue-500/25 font-medium whitespace-nowrap">
              Mode: {user.calling_mode}
            </span>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            <Link
              href="/dialer"
              className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-slate-700 bg-slate-800 text-slate-100 lg:border-slate-200 lg:dark:border-slate-700/80 lg:bg-slate-50 lg:dark:bg-slate-800/70 lg:hover:bg-slate-100 lg:dark:hover:bg-slate-800 lg:text-slate-700 lg:dark:text-slate-200 text-xs font-semibold transition"
            >
              <PhoneCall className="w-3.5 h-3.5 text-blue-400 lg:text-[#2563EB] lg:dark:text-blue-400" /> Dialer
            </Link>
            {user.can_bulk_upload && (
              <button
                onClick={() => setUploadOpen(true)}
                title="Upload Excel"
                className="p-2 sm:px-4 sm:py-1.5 rounded-xl sm:rounded-full bg-[#2563EB] hover:bg-blue-600 text-white text-xs font-semibold shadow-sm flex items-center gap-1.5 transition whitespace-nowrap"
              >
                <FileUp className="w-4 h-4 sm:w-3.5 sm:h-3.5" />
                <span className="hidden sm:inline">Upload Excel</span>
              </button>
            )}

            {/* Connected status pill */}
            <div
              title="Mock Telephony + WhatsApp Sandbox Ready"
              className="hidden md:flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-xs font-medium border border-emerald-200 dark:border-emerald-500/25"
            >
              <Wifi className="w-3.5 h-3.5" />
              <span>Connected</span>
            </div>

            {/* Notification Bell */}
            <div className="relative">
              <button
                onClick={() => {
                  setNotifOpen(!notifOpen);
                  if (!notifOpen) loadNotifications();
                }}
                className="relative p-2 rounded-xl hover:bg-slate-800 text-slate-200 lg:hover:bg-slate-100 lg:dark:hover:bg-slate-800 lg:text-slate-600 lg:dark:text-slate-300"
              >
                <Bell className="w-4 h-4" />
                {unreadNotifs > 0 && (
                  <span className="absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full bg-red-500 text-white text-[10px] flex items-center justify-center font-bold">
                    {unreadNotifs}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-white dark:bg-slate-900 rounded-2xl shadow-xl border border-slate-200 dark:border-slate-800 z-40 overflow-hidden">
                  <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
                    <span className="text-xs font-semibold">Notifications</span>
                    <button
                      onClick={markAllRead}
                      className="text-xs text-blue-600 hover:underline font-medium"
                    >
                      Mark all read
                    </button>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
                    {notifs.length === 0 ? (
                      <div className="p-4 text-xs text-slate-500 text-center">
                        No notifications yet
                      </div>
                    ) : (
                      notifs.map((n) => (
                        <div
                          key={n.id}
                          className={`p-3 text-xs ${
                            n.is_read ? "opacity-70" : "bg-blue-50/50 dark:bg-blue-950/20"
                          }`}
                        >
                          <div className="font-semibold text-slate-800 dark:text-slate-100">
                            {n.title}
                          </div>
                          <div className="text-slate-500 mt-0.5">{n.body}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Dark Mode Toggle */}
            <button
              onClick={toggleDarkMode}
              title="Toggle Light / Dark Mode"
              className="p-2 rounded-xl hover:bg-slate-800 text-slate-200 lg:hover:bg-slate-100 lg:dark:hover:bg-slate-800 lg:text-slate-600 lg:dark:text-slate-300"
            >
              {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            {/* User Chip */}
            <div className="flex items-center gap-2 pl-2 border-l border-slate-700 lg:border-slate-200 lg:dark:border-slate-800">
              <div className="text-right hidden sm:block">
                <div className="text-xs font-semibold leading-tight">{user.full_name}</div>
                <div className="text-[10px] font-bold text-blue-400 lg:text-blue-600">{user.role}</div>
              </div>
              <button
                onClick={logout}
                title="Logout"
                className="p-2 rounded-xl hover:bg-red-500/20 text-slate-200 hover:text-red-300 lg:hover:bg-red-50 lg:dark:hover:bg-red-950/50 lg:text-slate-500 lg:hover:text-red-600"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </div>
        </header>

        <main className="flex-1 overflow-auto p-3 pb-20 sm:p-6 lg:pb-6">{children}</main>

        {/* Native Mobile Bottom Navigation Bar */}
        <nav className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-[#0F172A] dark:bg-[#090F1E] border-t border-slate-800 px-1.5 py-1.5 grid grid-cols-5 gap-1 shadow-2xl">
          {[
            { label: "Home", href: "/dashboard", icon: LayoutDashboard },
            { label: "Leads", href: "/leads", icon: Users },
            { label: "Dialer", href: "/dialer", icon: PhoneCall },
            { label: "Inbox", href: "/inbox", icon: MessageSquare },
            { label: "Tasks", href: "/followups", icon: CalendarClock },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = pathname === tab.href;
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex flex-col items-center justify-center py-1.5 rounded-xl text-[10px] font-semibold transition ${
                  active
                    ? "bg-[#2563EB] text-white shadow-sm"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="w-4 h-4 mb-0.5" />
                <span>{tab.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <BulkUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onSuccess={() => {
          refreshCounts();
          loadNotifications();
          onImportCompleted?.();
        }}
      />
    </div>
  );
}
