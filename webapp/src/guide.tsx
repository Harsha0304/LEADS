import { ReactNode } from "react";
import { BarChart3, Bell, BellRing, CircleQuestionMark, Clock3, Command, Flame, KanbanSquare, KeyRound, LayoutDashboard, MessageCircle, Mic, Moon, PlugZap, Rocket, Search, Settings, ShieldCheck, Sparkles, Trophy, UserRound, Users, UsersRound } from "lucide-react";
import { can, User } from "./api";

/* Everything the tutorial says lives here, so the guided tour and the Profile > Feature guide always agree.
   Each feature only shows to people whose role can actually use it. */

export type Feature = {
  id: string; // sidebar links carry data-tour="nav-<id>"
  icon: ReactNode;
  to: string;
  show: (u: User) => boolean;
  title: (u: User) => string;
  what: (u: User) => string;
  todo: (u: User) => string[];
};

export type Step = { id: string; icon: ReactNode; title: string; text: string; todo?: string[]; target?: string; nav?: boolean };

export const ROLE_LABEL: Record<User["role"], string> = { admin: "an Admin", manager: "a Manager", agent: "a Sales Agent" };
export const ROLE_BLURB: Record<User["role"], string> = {
  admin: "Full access: every lead, the whole team, users, roles, integrations and settings.",
  manager: "Sees every lead and the whole team, reassigns leads, reads reports and watches attendance.",
  agent: "Works their own leads: claims new ones, calls, messages on WhatsApp and follows up.",
};

const mgr = (u: User) => can(u, "leads.view_all");
const P = (perm: string) => (u: User) => can(u, perm);
const always = () => true;

export const FEATURES: Feature[] = [
  {
    id: "dashboard", icon: <LayoutDashboard size={18} />, to: "/", show: always,
    title: () => "Dashboard",
    what: (u) => (mgr(u)
      ? "Your control room: new leads this week, overdue follow-ups, conversion rate, unassigned leads, lead flow, lead sources, the sales funnel and every agent's workload."
      : "Your day at a glance: new leads, overdue follow-ups, your conversion rate and the latest activity on your leads."),
    todo: (u) => (mgr(u)
      ? ["Start with the orange Unassigned leads card and give those leads an owner.", "Check Team performance for anyone with overdue follow-ups.", "Click any card to jump straight to the leads behind the number."]
      : ["Look at Overdue follow-ups first and clear them.", "Click any card to jump straight to those leads."]),
  },
  {
    id: "pool", icon: <Flame size={18} />, to: "/pool", show: always,
    title: () => "New leads",
    what: (u) => (can(u, "leads.claim")
      ? "Fresh leads from Meta ads, Google ads and the website land here before anyone owns them. The first agent to press Claim gets the lead, so speed wins. A bell and a sound tell you the moment one arrives."
      : "Leads nobody owns yet. They wait here until an agent claims them or you assign them; nothing is assigned automatically, so check this page for leads that are waiting."),
    todo: (u) => (can(u, "leads.claim")
      ? ["Press Claim this lead, then call the customer straight away from the Android app.", "\"Too late\" means a colleague was faster. Try the next one.", "Keep the site open and allow notifications so you never miss a new lead."]
      : ["Open a lead and choose Reassign to give it to a specific agent.", "Or tick several on All leads and reassign them together."]),
  },
  {
    id: "leads", icon: <Users size={18} />, to: "/leads", show: always,
    title: (u) => (mgr(u) ? "All leads" : "My leads"),
    what: (u) => (mgr(u)
      ? "Every lead in the company, with search, status filters and an agent filter. Open a lead to see its whole history: calls, notes, WhatsApp, recordings and follow-ups."
      : "Every lead that belongs to you, with search and status filters. Open a lead to message the customer and log what happened. Calls are placed from the Android app."),
    todo: (u) => (can(u, "leads.assign")
      ? ["Tick leads (or the top box for the whole page), choose an agent, press Reassign. Use \"Select all\" to move everything that matches your filters, even across pages.",
         "To move all of one agent's leads: filter by that agent, select all, then reassign.",
         "Filter Unassigned to find leads waiting for an owner. Return to pool puts them back for agents to claim.",
         ...(can(u, "leads.export") ? ["Export downloads every lead that matches your filters as a CSV file (every export is logged)."] : [])]
      : ["Call the customer from the Android app, then open the lead here and write what they said under Save update.", "Change the status as the customer moves forward (Contacted, Interested, Site visit…).", "Use Add lead for walk-ins and phone enquiries that did not come from an ad."]),
  },
  {
    id: "pipeline", icon: <KanbanSquare size={18} />, to: "/leads?view=board", show: P("pipeline.board"),
    title: () => "Pipeline",
    what: () => "A board with one column per stage. Drag a lead card from column to column as the customer moves forward.",
    todo: () => ["Drag a lead along New, Contacted, Interested, Site visit, Negotiation, Won.", "Moving a lead to Won asks for the deal value. Enter it so reports and incentives are right.", "Lost and Unreachable keep a lead on record without cluttering your day."],
  },
  {
    id: "whatsapp", icon: <MessageCircle size={18} />, to: "/whatsapp", show: (u) => can(u, "whatsapp.send") || can(u, "whatsapp.view_all"),
    title: () => "WhatsApp",
    what: () => "The shared inbox for the company WhatsApp number. Every message shows which team member sent it. WhatsApp allows free typing only within 24 hours of the customer's last message; after that only approved templates can be sent.",
    todo: () => ["Open conversations with a red unread number first.", "\"Replying open\" means you can type freely. \"Template only\" means pick an approved template.", "The same chat is on every lead, under its WhatsApp tab."],
  },
  {
    id: "followups", icon: <BellRing size={18} />, to: "/followups", show: always,
    title: () => "Follow-ups",
    what: (u) => (mgr(u) ? "Every follow-up scheduled by the team, in time order. Red means overdue." : "Your reminders, in time order. Red means overdue."),
    todo: () => ["Work from the top: call the customer from the Android app, then press Done.", "On a lead, schedule the next follow-up (In 3 hours, Tomorrow 10 AM, In 3 days, Next week or a custom time) so no lead goes cold."],
  },
  {
    id: "recordings", icon: <Mic size={18} />, to: "/recordings", show: always,
    title: () => "Call library",
    what: (u) => (can(u, "recordings.view_all")
      ? "Every recorded call from the team, kept safely as evidence. Playing a recording is logged."
      : "Your recorded calls, kept safely as evidence. Playing a recording is logged."),
    todo: (u) => ["Press play on a call to listen back before your next conversation.",
      "Calls are placed from the Android app only; the website has no call button. A recording appears here once the phone has uploaded it.",
      ...(can(u, "integrations.manage") ? ["Still empty after calls? Open Integrations, make sure Amazon S3 shows Connected, and press Test connection."] : [])],
  },
  {
    id: "leaderboard", icon: <Trophy size={18} />, to: "/leaderboard", show: P("leaderboard.view"),
    title: () => "Leaderboard",
    what: () => "Ranks the team by deals won, then site visits, updated live. Money figures such as incentives are private to each person and to managers.",
    todo: () => ["Check your rank and what it takes to pass the next person.", "Won deals and site visits are what move you up."],
  },
  {
    id: "reports", icon: <BarChart3 size={18} />, to: "/reports", show: P("reports.view"),
    title: () => "Team reports",
    what: () => "Per-agent numbers: leads assigned and handled, calls, WhatsApp, site visits, wins, revenue, response time and SLA breaches, plus a log of who handled each customer and how each campaign performed.",
    todo: (u) => ["Pick a period, then open an agent for a drill-down.", "Use the handling log to see who touched a customer and when.", ...(can(u, "reports.export") ? ["Export to CSV when you need it (every export is logged)."] : [])],
  },
  {
    id: "attendance", icon: <Clock3 size={18} />, to: "/attendance", show: P("attendance.view"),
    title: () => "Attendance",
    what: () => "Sign-in and sign-out times, hours worked and, only where an admin has switched it on, field location.",
    todo: () => ["See who is online right now and how long they have worked today.", "Location sharing applies only to people it was enabled for, and they always see a banner while it is on."],
  },
  {
    id: "team", icon: <UsersRound size={18} />, to: "/team", show: P("users.manage"),
    title: () => "Team",
    what: () => "Add users, set their role and phone number (the Office line rings this number) and deactivate people who leave. History is always kept.",
    todo: () => ["Add user: name, email, role and a temporary password of at least 12 characters.", "Deactivate instead of deleting when someone leaves. Their leads and calls stay on record, so reassign their leads from All leads."],
  },
  {
    id: "settings", icon: <Settings size={18} />, to: "/settings", show: P("settings.view"),
    title: () => "Automation & setup",
    what: () => "How the system behaves by itself: automatic WhatsApp welcome and nudge messages, reminders, response-time (SLA) targets, phone masking and the incentive plan.",
    todo: (u) => ["Add your approved WhatsApp templates here so chats and automations can use them.", can(u, "settings.manage") ? "Changes save instantly." : "You can view these settings; an admin changes them."],
  },
  {
    id: "integrations", icon: <PlugZap size={18} />, to: "/integrations", show: P("integrations.manage"),
    title: () => "Integrations",
    what: () => "Connect the company WhatsApp number and Amazon S3 for call recordings, and test each connection. Keys are encrypted and never shown again.",
    todo: () => ["Fill in a card, save it, then press Test connection.", "Secrets are write-only: to change one, type the new value over it.", "Every change is recorded in the audit log."],
  },
  {
    id: "roles", icon: <KeyRound size={18} />, to: "/roles", show: P("roles.manage"),
    title: () => "Roles & access",
    what: () => "A matrix of what Admin, Manager and Agent may do, on the website and on the Android app.",
    todo: () => ["Tick or untick a permission to change it for everyone in that role. It applies within seconds.", "Admins always keep full access, so nobody can lock themselves out."],
  },
  {
    id: "audit", icon: <ShieldCheck size={18} />, to: "/audit", show: P("audit.view"),
    title: () => "Audit log",
    what: () => "A tamper-resistant record of sign-ins, recording plays, reassignments, status changes and exports: who did what, and when.",
    todo: () => ["Search by a person or an action to answer \"who changed this?\".", "Nothing here can be edited or deleted."],
  },
];

/** The small things in the top bar and sidebar footer. */
const SHORTCUTS: Step[] = [
  { id: "search", icon: <Search size={18} />, title: "Search", target: ".topbar .search", text: "Type a name, phone number or city and press Enter to find a lead. Results open in the leads list." },
  { id: "cmdk", icon: <Command size={18} />, title: "Quick jump", target: '[data-tour="cmdk"]', text: "Press Ctrl+K (Cmd+K on a Mac) anywhere, then type to jump to a page, find a lead or run an action such as signing out." },
  { id: "shift", icon: <Clock3 size={18} />, title: "Your working time", target: ".topbar .shift", text: "Today's working time. It counts while this site is open and in front of you, and it feeds the Attendance page." },
  { id: "bell", icon: <Bell size={18} />, title: "Alerts", target: ".topbar .bell", text: "New leads, follow-ups that are due, WhatsApp replies and slow responses show up here with a sound. Allow browser notifications when asked so you hear them from other tabs too." },
  { id: "theme", icon: <Moon size={18} />, title: "Light or dark", target: '[data-tour="theme"]', text: "Switch between light and dark mode. The choice is remembered on this device." },
  { id: "help", icon: <CircleQuestionMark size={18} />, title: "Help is always here", target: '[data-tour="help"]', text: "Press this question-mark button to replay this tour whenever you like." },
];

export function tourSteps(u: User): Step[] {
  const first = (u.name || "").trim().split(/\s+/)[0] || "there";
  const typical = mgr(u)
    ? ["Dashboard: give every Unassigned lead an owner.", "Team performance: look for overdue follow-ups.", "Team reports: review the week."]
    : ["New leads: claim a lead, then call the customer from the Android app.", "On the lead: write what the customer said, Save update.", "Schedule the next follow-up, then work the red ones each morning."];
  return [
    { id: "welcome", icon: <Rocket size={18} />, title: `Welcome, ${first}!`, text: `You're signed in as ${ROLE_LABEL[u.role]}. This short tour shows what each part of the platform does and what to do next. It takes about two minutes. You can skip it now and replay it any time from your Profile.` },
    ...FEATURES.filter((f) => f.show(u)).map((f): Step => ({ id: f.id, icon: f.icon, title: f.title(u), text: f.what(u), todo: f.todo(u), target: `[data-tour="nav-${f.id}"]`, nav: true })),
    ...SHORTCUTS,
    { id: "profile", icon: <UserRound size={18} />, title: "Your profile", target: '[data-tour="profile"]', nav: true, text: "Open your profile to see your account, change your password, replay this tutorial and read the full feature guide whenever you need it." },
    { id: "done", icon: <Sparkles size={18} />, title: "You're ready!", text: "A typical day:", todo: typical },
  ];
}
