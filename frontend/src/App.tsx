import { shortcutLink } from "./shortcutNavigation";
import { Children, isValidElement, type ReactNode, Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api, ApiError, errorMessage, clearCaches, auth, getCompany, getSession, lookupContext, restoreDeskSession, setCompany, setProfile, setSession, type AuthMode, type Profile, type ReportInfo, type SavedReportInfo, type ThemeState, type BrandingState } from "./api";
import { resetScripts } from "./clientScripts";
import { recordVisit } from "./shortcuts";
import AppearanceMenu from "./components/AppearanceMenu";
import CompanySwitcher from "./components/CompanySwitcher";
import FormView from "./components/FormView";
import WarningToasts from "./components/WarningToasts";
import ListView from "./components/ListView";
import Login from "./components/Login";
import { ChangePasswordRequired } from "./components/PasswordScreens";
import NotificationBell from "./components/NotificationBell";
import SearchBox from "./components/SearchBox";
import WelcomePage, { WelcomeGate } from "./components/WelcomePage";
import DataImportPage from "./components/DataImportPage";
import Icon, { type IconName } from "./ui/Icon";
import NotificationsPage from "./components/NotificationsPage";
import ActivityCentre from "./components/ActivityCentre";
import MaintenanceScreen, { type MaintenanceInfo } from "./components/MaintenanceScreen";
import DocTypeCreator from "./components/DocTypeCreator";
import ObjectManager from "./components/ObjectManager";
import CustomizeForm from "./components/CustomizeForm";
import ReportBuilder from "./components/ReportBuilder";
import { FinancialReportRun, FinancialReportDetail } from "./components/FinancialReportPages";
import { AskHost } from "./ui/ask";
import SignatureButton from "./components/SignatureButton";
import ReportView from "./components/ReportView";
import ThemeSettings from "./components/ThemeSettings";
import DisplayFormatSettings from "./components/DisplayFormatSettings";
import BrandingSettings from "./components/BrandingSettings";
import PrintBrandingSettings from "./components/PrintBrandingSettings";
import PlatformCompanies from "./components/PlatformCompanies";
import { setDisplayFormat } from "./format";
import ServerConsole from "./components/ServerConsole";
import PublishPanel from "./components/PublishPanel";
import PublicWebsite from "./components/PublicWebsite";
const PortalApp = lazy(() => import("./portal/PortalApp"));
const FinancialControlCentre = lazy(() => import("./components/FinancialControlCentre"));
const MergeRecords = lazy(() => import("./components/MergeRecords"));
const SystemHealth = lazy(() => import("./components/SystemHealth"));
const TodoList = lazy(() => import("./components/TodoList"));
const ControlsCheck = lazy(() => import("./components/ControlsCheck"));
const InvestmentPortfolio = lazy(() => import("./components/InvestmentPortfolio"));
const SupportDesk = lazy(() => import("./components/SupportDesk"));
const BroadcastCentre = lazy(() => import("./components/BroadcastCentre"));
const ConsolidationCentre = lazy(() => import("./components/ConsolidationCentre"));
const GovernanceCentre = lazy(() => import("./components/GovernanceCentre"));
const GlReview = lazy(() => import("./components/GlReview"));
const ShortcutHub = lazy(() => import("./components/ShortcutHub"));
const PortalAccess = lazy(() => import("./components/PortalAccess"));
const PeopleAccess = lazy(() => import("./components/PeopleAccess"));
const BudgetWorkbench = lazy(() => import("./components/BudgetWorkbench"));
import DataMigrationPackage from "./components/DataMigrationPackage";
const MigrationCentre = lazy(() => import("./components/MigrationCentre"));
import DashboardPage from "./components/DashboardPage";
import DocumentCorrectionsInbox from "./components/DocumentCorrectionsInbox";
import WorkspaceLanding from "./components/WorkspaceLanding";
import WorkflowPage from "./components/WorkflowPage";
import SetupCopyPage from "./components/SetupCopyPage";
import PrintWebsitePage from "./components/PrintWebsitePage";
import SecuritySettings from "./components/SecuritySettings";
import Employee360 from "./components/Employee360";
import PerformancePortal from "./components/PerformancePortal";
import EmployeeSelfService from "./components/EmployeeSelfService";
import ApplicationAreas from "./components/ApplicationAreas";
import AppHub from "./components/AppHub";
import VisualisationCentre, {VisualisationSidebar} from "./components/VisualisationCentre";
import { visualHash, visualModules } from "./visualisation";
import { isHrType, visibleHubs, unlistedNavigationTypes } from "./hubs";
import CompanySetupPage from "./components/CompanySetupPage";
import { navigate, useRoute } from "./router";
import { applyTheme } from "./theme";
import { loadInstalledAppExtensions } from "./appExtensions";
import type { DocTypeInfo } from "./types";

// Rarely-used admin and studio screens load on demand so the first paint ships less JavaScript.
const DeveloperStudio = lazy(() => import("./components/DeveloperStudio"));
const AIStudio = lazy(() => import("./components/AIStudio"));
const LayoutDesigner = lazy(() => import("./components/LayoutDesigner"));
const FinancialReportDesigner = lazy(() => import("./components/FinancialReportDesigner"));
const FinancialReportingCentre = lazy(() => import("./components/FinancialReportingCentre"));
const OperationalCentre = lazy(() => import("./components/OperationalCentre"));
const TaxCentre = lazy(() => import("./components/TaxCentre"));
const TreasuryCentre = lazy(() => import("./components/TreasuryCentre"));
const FinanceRequestsCentre = lazy(() => import("./components/FinanceRequestsCentre"));
const RecruitmentCentre = lazy(() => import("./components/RecruitmentCentre"));
const UpdateCentre = lazy(() => import("./components/UpdateCentre"));
const BankReconciliationCentre = lazy(() => import("./components/BankReconciliationCentre"));
const WorkspaceDesigner = lazy(() => import("./components/WorkspaceDesigner"));
const NotificationAutomationCentre = lazy(() => import("./components/NotificationAutomationCentre"));
const RuleStudio = lazy(() => import("./components/RuleStudio"));
const LeaveManagementCentre = lazy(() => import("./components/LeaveManagementCentre"));
const TrainingCentre = lazy(() => import("./components/TrainingCentre"));
const HRGovernanceCentre = lazy(() => import("./components/HRGovernanceCentre"));
const RolePermissionManager = lazy(() => import("./components/RolePermissionManager"));

interface Toast { id: number; message: string; indicator: string }

export default function App() {
  const route = useRoute();
  const [navQuery, setNavQuery] = useState("");
  const [navNone, setNavNone] = useState(false);
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [sessionError, setSessionError] = useState(false);
  const [sessionDetail, setSessionDetail] = useState("");
  const [catalogue, setCatalogue] = useState<"loading" | "ready" | "failed">("loading");
  const [catalogueIssues, setCatalogueIssues] = useState<string[]>([]);
  const [sessionAttempt, setSessionAttempt] = useState(0);
  const [signedIn, setSignedIn] = useState(false);
  const [profile, setProfileState] = useState<Profile | null>(null);
  const [companyId, setCompanyId] = useState<string | null>(null);
  const [types, setTypes] = useState<DocTypeInfo[]>([]);
  const [catalogueRevision, setCatalogueRevision] = useState(0);
  const [epoch, setEpoch] = useState(0);              // bumped when the company changes: remounts every view
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [theme, setTheme] = useState<ThemeState | null>(null);
  const [branding, setBranding] = useState<BrandingState | null>(null);
  const [reports, setReports] = useState<ReportInfo[]>([]);
  const [hubDefinitions, setHubDefinitions] = useState<import("./api").AppHubDefinition[]>([]);
  const [maintenance, setMaintenance] = useState<MaintenanceInfo | null>(null);
  const [devtools, setDevtools] = useState(false);
  const [savedReports, setSavedReports] = useState<SavedReportInfo[]>([]);
  const [, setExtensionRevision] = useState(0);
  const [, setFormatRevision] = useState(0);        // re-draw the screen once the company's date and number format has arrived

  const applyProfile = useCallback((p: Profile | null) => {
    setProfile(p); setProfileState(p);
    if (!p) { setSignedIn(false); setCompany(null); setCompanyId(null); return; }
    const usable = p.companies.filter((c) => c.status === "active" && c.roles.length > 0);
    const requested = new URLSearchParams(window.location.search).get("hub_company");
    if (requested !== null) {
      const url = new URL(window.location.href); url.searchParams.delete("hub_company");
      window.history.replaceState(null, "", url);
      const chosen = usable.some(c => c.id === requested) ? requested : null;
      setCompany(chosen); setCompanyId(chosen); setSignedIn(true); return;
    }
    const stored = getCompany();
    const pick = (stored && usable.some((c) => c.id === stored) && stored) || (p.default_company && usable.some((c) => c.id === p.default_company) && p.default_company) || (p.active_company && usable.some((c) => c.id === p.active_company) && p.active_company)
      || (usable.length === 1 ? usable[0].id : null);
    setCompany(pick || null); setCompanyId(pick || null); setSignedIn(true);
  }, []);

  useEffect(() => {
    api.themePublic().then((t) => applyTheme(t, {})).catch(() => { /* the built-in fallback tokens apply */ });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setSessionError(false);
    restoreDeskSession(controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.mode === "password") applyProfile(result.profile);
      else setSignedIn(result.signedIn);
      // Publish the mode last: Login must not mount while /auth/me is pending.
      setMode(result.mode);
    }).catch((e) => {
      if (!controller.signal.aborted) { setSessionDetail(e instanceof ApiError ? (e.status ? `The server answered ${e.status}: ${e.message}` : e.message) : "The server could not be reached."); setSessionError(true); }
    });
    return () => controller.abort();
  }, [applyProfile, sessionAttempt]);

  useEffect(() => {
    // A 401 on one request is not proof the session is gone (a request can race the cookie on reload).
    // Ask the server once before dropping to the login page, and keep the screen on "Restoring session…" meanwhile.
    let checking = false;
    const on = () => {
      if (checking) return;
      checking = true;
      auth.me().then(
        (p) => { applyProfile(p); },
        (e) => { if (e instanceof ApiError && e.status === 401) { resetScripts(); setTypes([]); applyProfile(null); } },
      ).finally(() => { checking = false; });
    };
    const refresh = () => { auth.me().then(applyProfile).catch(() => { /* not signed in */ }); };
    window.addEventListener("velora:profile-changed", refresh);
    window.addEventListener("velora:unauthorized", on);
    return () => { window.removeEventListener("velora:unauthorized", on); window.removeEventListener("velora:profile-changed", refresh); };
  }, [applyProfile]);

  const ready = mode !== null && signedIn && (mode === "developer" || !!companyId);
  useEffect(() => { if (ready) recordVisit(window.location.hash); }, [route, ready, companyId]);
  useEffect(() => {
    if (!ready) return;
    const refresh = () => { clearCaches(); setCatalogueRevision(n => n + 1); };
    window.addEventListener("velora:metadata-changed", refresh);
    return () => { window.removeEventListener("velora:metadata-changed", refresh); };
  }, [ready, companyId]);
  useEffect(() => {
    if (!ready) { setTypes([]); setHubDefinitions([]); setReports([]); setCatalogue("loading"); return; }
    let cancelled = false;
    const controller = new AbortController();
    setCatalogue("loading");
    // Each part of the catalogue loads on its own and is tried again (a slow database or a connection reset often clears in a second);
    // a part that still fails is named in the notice, and the parts that did load stay usable.
    const attempt = async <T,>(label: string, load: (signal: AbortSignal) => Promise<T>, apply: (v: T) => void, clear: () => void) => {
      let last: unknown;
      for (let i = 0; i < 3 && !cancelled; i++) {
        try { const v = await load(controller.signal); if (!cancelled) apply(v); return; }
        catch (e) { last = e; if (controller.signal.aborted) return; await new Promise(r => setTimeout(r, 800 * (i + 1) * (i + 1))); }
      }
      if (!cancelled) clear();
      throw Object.assign(new Error(errorMessage(last)), { label });
    };
    const docs = attempt("document types", api.doctypes, setTypes, () => setTypes([]));
    const reports = attempt("reports", api.reports, setReports, () => setReports([]));
    const hubs = attempt("application hubs", api.appHubs, setHubDefinitions, () => setHubDefinitions([]));
    Promise.allSettled([docs, reports, hubs]).then(results => {
      if (cancelled) return;
      const failed = results.filter((r): r is PromiseRejectedResult => r.status === "rejected").map(r => `${(r.reason as {label?: string}).label}: ${(r.reason as Error).message}`);
      setCatalogueIssues(failed);
      setCatalogue(failed.length ? "failed" : "ready");
    });
    return () => { cancelled = true; controller.abort(); };
  }, [ready, companyId, epoch, catalogueRevision]);
  useEffect(() => {
    if (!ready) return;
    let dispose: (() => void) | undefined;
    let cancelled = false;
    loadInstalledAppExtensions().then((cleanup) => {
      if (cancelled) cleanup();
      else { dispose = cleanup; setExtensionRevision((value) => value + 1); }
    }).catch((error) => console.error("Velora app extensions could not be loaded", error));
    return () => { cancelled = true; dispose?.(); };
  }, [ready, companyId, epoch]);

  useEffect(() => {
    if (!ready) { setTheme(null); setBranding(null); setReports([]); setSavedReports([]); setDevtools(false); return; }
    let cancelled = false;
    api.savedReports().then(v => { if (!cancelled) setSavedReports(v); }).catch(() => { if (!cancelled) setSavedReports([]); });
    api.devtoolsStatus().then(d => { if (!cancelled) setDevtools(d.available); }).catch(() => { if (!cancelled) setDevtools(false); });
    api.theme().then(t => { if (!cancelled) { setTheme(t); applyTheme(t); } }).catch(() => { if (!cancelled) setTheme(null); });
    api.displayFormat().then(f => { if (!cancelled) { setDisplayFormat(f); setFormatRevision(n => n + 1); } }).catch(() => { if (!cancelled) setDisplayFormat(null); });
    api.applicationBranding().then(v => { if (!cancelled) setBranding(v); }).catch(() => { if (!cancelled) setBranding(null); });
    return () => { cancelled = true; };
  }, [ready, companyId, epoch]);

  useEffect(() => {                                        // menu search: shows only matching links, opening their groups
    const aside = document.querySelector(".shell > aside");
    if (!aside) return;
    const q = navQuery.trim().toLowerCase();
    aside.toggleAttribute("data-nav-search", !!q);
    let found = 0;
    aside.querySelectorAll(".nav-area > div, .nav-standalone > div").forEach((g) => {
      const heading = g.querySelector(":scope > h3");
      if (!heading) return;                                  // the brand bar and the search box are not menu groups
      const groupHit = !!q && ((heading.textContent || "") + " " + (g.closest(".nav-area")?.querySelector("summary")?.textContent || "")).toLowerCase().includes(q);
      let any = false;
      g.querySelectorAll(":scope > a").forEach((a) => {
        const hit = !q || groupHit || (a.textContent || "").toLowerCase().includes(q);
        (a as HTMLElement).hidden = !hit;
        if (hit) { any = true; found += 1; }
      });
      (g as HTMLElement).hidden = !!q && !any;
    });
    aside.querySelectorAll<HTMLDetailsElement>(".nav-area").forEach(area => {
      area.hidden = !!q && !Array.from(area.querySelectorAll<HTMLElement>(":scope > div")).some(g => !g.hidden);
      if (q && !area.hidden) area.open = true;
    });
    setNavNone(!!q && found === 0);
  }, [navQuery, types, reports, savedReports, branding, theme, devtools, route.kind, route.name, route.doctype]);

  useEffect(() => {
    const aside = document.querySelector(".shell > aside");
    if (!aside) return;
    const toggleHeading = (heading: HTMLElement | null) => {
      if (!heading || !aside.contains(heading)) return;
      const group = heading.parentElement;
      if (!group) return;
      const collapsed = group.getAttribute("data-nav-collapsed") === "true";
      group.setAttribute("data-nav-collapsed", collapsed ? "false" : "true");
      heading.setAttribute("aria-expanded", collapsed ? "true" : "false");
    };
    const onClick = (event: Event) => toggleHeading((event.target as HTMLElement).closest("h3"));
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const heading = (event.target as HTMLElement).closest("h3");
      if (!heading) return;
      event.preventDefault(); toggleHeading(heading);
    };
    aside.addEventListener("click", onClick);
    aside.addEventListener("keydown", onKeyDown as EventListener);
    aside.querySelectorAll("h3").forEach((h) => { h.setAttribute("role", "button"); h.setAttribute("tabindex", "0"); h.setAttribute("aria-expanded", h.parentElement?.getAttribute("data-nav-collapsed") === "true" ? "false" : "true"); });
    aside.querySelectorAll(".nav-area > div, .nav-standalone > div").forEach((g) => { const open = !!g.querySelector("a.active"); g.setAttribute("data-nav-collapsed", open ? "false" : "true"); g.querySelector("h3")?.setAttribute("aria-expanded", open ? "true" : "false"); });
    aside.querySelectorAll<HTMLDetailsElement>(".nav-area").forEach(area => { if (area.querySelector("a.active")) area.open = true; });
    aside.querySelectorAll("a").forEach((a) => { if (a.classList.contains("active")) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });   // screen readers: where you are
    return () => { aside.removeEventListener("click", onClick); aside.removeEventListener("keydown", onKeyDown as EventListener); };
  }, [types, reports, savedReports, branding, theme, devtools, route.kind, route.name, route.doctype]);

  useEffect(() => {
    const on = (e: Event) => {
      const { message, indicator } = (e as CustomEvent).detail;
      const id = Date.now() + Math.random();
      setToasts((t) => [...t, { id, message, indicator }]);
      setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
    };
    window.addEventListener("velora:msg", on);
    return () => window.removeEventListener("velora:msg", on);
  }, []);

  useEffect(() => {                                      // the builder tells the shell when a saved report is added/renamed/deleted
    const on = () => { api.savedReports().then(setSavedReports).catch(() => undefined); };
    window.addEventListener("velora:saved-reports-changed", on);
    return () => window.removeEventListener("velora:saved-reports-changed", on);
  }, []);

  useEffect(() => {
    const on = (e: Event) => setMaintenance((e as CustomEvent<MaintenanceInfo>).detail);
    window.addEventListener("velora:maintenance", on);
    return () => window.removeEventListener("velora:maintenance", on);
  }, []);
  useEffect(() => {
    const on = () => { api.applicationBranding().then(setBranding).catch(() => undefined); };
    window.addEventListener("velora:branding-changed", on);
    return () => window.removeEventListener("velora:branding-changed", on);
  }, []);
  useEffect(() => {
    const href = branding?.branding.favicon_url;
    if (!href) return;
    let link = document.querySelector('link[rel="icon"]') as HTMLLinkElement | null;
    if (!link) { link = document.createElement("link"); link.rel = "icon"; document.head.appendChild(link); }
    link.href = href;
  }, [branding?.branding.favicon_url]);

  async function chooseCompany(id: string) {
    await auth.switchCompany(id);                    // validates access server-side; no new sign-in
    setCompany(id); resetScripts(); setTypes([]); setReports([]); setSavedReports([]); setBranding(null); setTheme(null); setDevtools(false); setHubDefinitions([]); setDisplayFormat(null); setCompanyId(id); setEpoch((e) => e + 1); navigate();
  }
  async function makeDefault(id: string | null) {
    await auth.setDefaultCompany(id);
    applyProfile(await auth.me());
  }
  async function signOut() {
    if (mode === "password") { try { await auth.logout(); } catch { /* already signed out */ } applyProfile(null); }
    else { setSession(null); setSignedIn(false); }
    resetScripts(); setTypes([]); navigate();
    api.themePublic().then((t) => applyTheme(t, {})).catch(() => undefined);
  }

  if (window.location.pathname.startsWith("/site/")) return <PublicWebsite />;
  if (window.location.pathname === "/portal" || window.location.pathname.startsWith("/portal/")) return <Suspense fallback={null}><PortalApp /></Suspense>;
  if (maintenance) return <MaintenanceScreen info={maintenance} />;
  if (mode === null) return sessionError
    ? <div className="panel" role="alert"><p>Unable to verify your session. Check your connection and try again.</p>{sessionDetail && <p className="muted">{sessionDetail}</p>}<button type="button" className="rbtn" onClick={() => { setSessionError(false); setSessionAttempt(n => n + 1); }}>Retry</button></div>
    : <div className="panel" role="status" aria-live="polite">Restoring session…</div>;
  if (!signedIn) return <Login mode={mode} onDone={async () => { if (mode === "password") { applyProfile(await auth.me()); } else setSignedIn(true); }} />;

  if (mode === "password" && profile?.force_change) return <ChangePasswordRequired email={profile.user.email} onDone={() => { applyProfile(null); setSignedIn(false); }} />;

  if (mode === "password" && !companyId) {
    const list = (profile?.companies ?? []).filter(c => c.status === "active" && c.roles.length > 0);
    return (
      <div className="login panel chooser">
        <h1>Choose a company</h1>
        <p className="muted">{list.length ? "Each company has its own separate database. You can switch at any time." : "You have not been given access to any company yet. Ask your administrator."}</p>
        <ul>{list.map((c) => (
          <li key={c.id}><button type="button" className="company-card" disabled={c.status !== "active"} onClick={() => chooseCompany(c.id)}>
            <strong>{c.name}</strong><small>{c.tenant} · {c.roles.join(", ")}{c.status !== "active" ? ` · ${c.status}` : ""}</small></button></li>
        ))}</ul>
        <div className="actions"><button type="button" className="rbtn" onClick={signOut}>Sign out</button></div>
      </div>
    );
  }

  // Everything about people and pay lives under "HR & People": the HR module plus the payroll, salary and employee-finance documents that sit in Finance.
  // All of ProjectOne's own groups (Agile, Planning, Execution, Resources ...) are shown as one "Projects" group, so project shortcuts are not scattered.
  const groupOf = (t: { app?: string; module?: string }) => t.app === "velora_projectone" ? "Projects" : (t.module || "Other");
  const hubList = visibleHubs(types, reports, hubDefinitions);
  const visualAreas = visualModules(types, reports, hubDefinitions);
  const visualArea = visualAreas.find(m=>m.id===route.name);
  const hrTypes = types.filter(isHrType);
  const brandedNames = new Set(branding?.branding.navigation.flatMap(group => group.items.map(item => item.doctype)) ?? []);
  const unlistedTypes = unlistedNavigationTypes(types, brandedNames);
  const modules = [...new Set(unlistedTypes.map(groupOf))];
  const identity = mode === "password" ? profile?.user.email : getSession()?.user;
  const activeCompanyRoles = profile?.companies.find((c) => c.id === companyId)?.roles ?? [];
  const developerRoles = (getSession()?.roles ?? "").split(",").map((r) => r.trim());
  const canUseHr360 = mode === "developer"
    ? developerRoles.some((r) => ["System Manager", "HR Manager", "HR Officer"].includes(r))
    : activeCompanyRoles.some((r) => ["System Manager", "HR Manager", "HR Officer"].includes(r));
  const canUseHrSelfService = mode === "developer"
    ? developerRoles.some((r) => ["Employee", "HR Manager", "HR Officer", "System Manager"].includes(r))
    : activeCompanyRoles.some((r) => ["Employee", "HR Manager", "HR Officer", "System Manager"].includes(r));
  const canSubmitHrLeave = mode === "developer"
    ? developerRoles.some((r) => ["System Manager", "HR Manager"].includes(r))
    : activeCompanyRoles.some((r) => ["System Manager", "HR Manager"].includes(r));
  return (
    <div className="shell">
      <WarningToasts />
      <aside>
        <div className="brand app-brand">{branding?.branding.logo_url ? <img src={branding.branding.logo_url} alt="" /> : null}<span>{branding?.branding.app_name || "Velora"}</span></div>
        {branding?.branding.tagline && <div className="app-tagline">{branding.branding.tagline}</div>}
        {route.kind === "visualisation" ? <VisualisationSidebar module={visualArea} report={route.query.report} modules={visualAreas}/> : <>
        <div className="nav-search"><Icon name="search" size={15} /><input type="search" value={navQuery} onChange={(e) => setNavQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setNavQuery(""); }} placeholder="Search the menu" aria-label="Search the menu" autoComplete="off" /></div>
        {navNone && <div className="nav-empty">Nothing in the menu matches "{navQuery.trim()}".</div>}
        <NavigationAreas>        {visualAreas.length > 0 && <div><h3><Icon name="chart" size={18}/><span>Visualisation</span></h3>{visualAreas.map(m=><a key={m.id} {...shortcutLink(visualHash(m.id))}>{m.title}</a>)}</div>}
        {hubList.length > 0 && <div><h3><Icon name="grid" size={18} /><span>App Hub</span></h3><a {...shortcutLink("#/hub")} className={route.kind === "hub" && !route.name ? "active" : ""}>All applications</a>{hubList.map(({ hub }) => <a key={hub.id} {...shortcutLink(`#/hub/${hub.id}`)} className={route.kind === "hub" && route.name === hub.id ? "active" : ""}>{hub.title}</a>)}</div>}
        <div data-area="Framework"><h3><Icon name="grid" size={18} /><span>Services</span></h3><a {...shortcutLink("#/applications")} className={route.kind === "applications" ? "active" : ""}>Application Areas</a><a {...shortcutLink("#/workspaces")} className={route.kind === "workspaces" ? "active" : ""}>Workspace Designer</a>{mode === "password" && <>
          <a {...shortcutLink("#/operational-centre")} className={route.kind === "operational-centre" ? "active" : ""}>Operational Centre</a>
          <a {...shortcutLink("#/people")} className={route.kind === "people" ? "active" : ""}>People &amp; Access</a>
          <a {...shortcutLink("#/portal-access")} className={route.kind === "portal-access" ? "active" : ""}>Portal Access</a>
          <a {...shortcutLink("#/todo")} className={route.kind === "todo" ? "active" : ""}>To-Do List</a>
          <a {...shortcutLink("#/shortcuts")} className={route.kind === "shortcuts" ? "active" : ""}>Shortcuts</a>
          {(activeCompanyRoles.includes("System Manager") || activeCompanyRoles.includes("Administrator")) && <>
            <a {...shortcutLink("#/merge-records")} className={route.kind === "merge-records" ? "active" : ""}>Merge Records</a>
            <a {...shortcutLink("#/system-health")} className={route.kind === "system-health" ? "active" : ""}>System Health</a>
          </>}
          {types.some(t => t.name === "Support Ticket") && <a {...shortcutLink("#/support")} className={route.kind === "support" ? "active" : ""}>Support Desk</a>}
          {types.some(t => t.name === "Broadcast") && <a {...shortcutLink("#/broadcasts")} className={route.kind === "broadcasts" ? "active" : ""}>Broadcast Centre</a>}
          <a {...shortcutLink("#/dashboards")} className={route.kind === "dashboards" ? "active" : ""}>Dashboards</a>
          <a {...shortcutLink("#/corrections")} className={route.kind === "corrections" ? "active" : ""}>Document Corrections Inbox</a>
          <a {...shortcutLink("#/rules")} className={route.kind === "rules" ? "active" : ""}>Rule Studio</a>
          <a {...shortcutLink("#/settings/workflows")} className={route.kind === "settings" && route.name === "workflows" ? "active" : ""}>Workflows</a>
          {devtools && <a {...shortcutLink("#/settings/role-permissions")} className={route.kind === "settings" && route.name === "role-permissions" ? "active" : ""}>Role & Field Permissions</a>}
          <a {...shortcutLink("#/settings/setup-copy")} className={route.kind === "settings" && route.name === "setup-copy" ? "active" : ""}>Setup Copy</a>
          <a {...shortcutLink("#/settings/notifications")} className={route.kind === "settings" && route.name === "notifications" ? "active" : ""}>Notification Centre</a>
          <a {...shortcutLink("#/settings/ai-studio")} className={route.kind === "ai-studio" ? "active" : ""}>AI & Advisors Studio</a>
          <a {...shortcutLink("#/activity")} className={route.kind === "activity" ? "active" : ""}>Activity Centre</a>
          <a {...shortcutLink("#/settings/print-website")} className={route.kind === "settings" && route.name === "print-website" ? "active" : ""}>Print & Website</a>
          <a {...shortcutLink("#/migration")} className={route.kind === "migration" ? "active" : ""}>Data Migration</a>
          <a {...shortcutLink("#/migration-centre")} className={route.kind === "migration-centre" ? "active" : ""}>Migration Package Centre</a>
          <a {...shortcutLink("#/settings/security")} className={route.kind === "settings" && route.name === "security" ? "active" : ""}>Sign-in security</a>
        </>}</div>
        {mode === "password" && profile?.user.is_platform_admin && <div data-area="Framework"><h3><Icon name="cog" size={18} /><span>Platform Administration</span></h3><a {...shortcutLink("#/platform")} className={route.kind === "platform" ? "active" : ""}>Company Administration</a><a {...shortcutLink("#/files")} className={route.kind === "files" ? "active" : ""}>Server Console</a><a {...shortcutLink("/platform/users/manage")}>Users, Roles & Access</a><a {...shortcutLink("#/updates")} className={route.kind === "updates" ? "active" : ""}>Update Centre</a><a {...shortcutLink("#/publish")} className={route.kind === "publish" ? "active" : ""}>Publish to GitHub</a></div>}
        {(theme?.can_edit || devtools) && <div data-area="Framework"><h3><Icon name="cog" size={18} /><span>Configuration</span></h3>
          {theme?.can_edit && <a {...shortcutLink("#/settings/display-format")} className={route.kind === "settings" && route.name === "display-format" ? "active" : ""}>Date & Number Format</a>}
          {theme?.can_edit && <a {...shortcutLink("#/settings/theme")} className={route.kind === "settings" && route.name === "theme" ? "active" : ""}>Theme</a>}
          {branding?.can_edit && <a {...shortcutLink("#/settings/branding")} className={route.kind === "settings" && route.name === "branding" ? "active" : ""}>Application Branding</a>}
          {devtools && <a {...shortcutLink("#/settings/developer-studio")} className={route.kind === "settings" && route.name === "developer-studio" ? "active" : ""}>Developer Studio</a>}
          {(theme?.can_edit || devtools) && <a {...shortcutLink("#/settings/customize-form")} className={route.kind === "settings" && route.name === "customize-form" ? "active" : ""}>Customize Form</a>}
          {(theme?.can_edit || devtools) && <a {...shortcutLink("#/settings/object-manager")} className={route.kind === "settings" && route.name === "object-manager" ? "active" : ""}>Document Types</a>}
          {devtools && <a {...shortcutLink("#/settings/doctype-creator")} className={route.kind === "settings" && route.name === "doctype-creator" ? "active" : ""}>DocType Creator</a>}
        </div>}
        <div data-area="Framework"><h3><Icon name="chart" size={18} /><span>Report Builder</span></h3><a {...shortcutLink("#/builder")} className={route.kind === "builder" && !route.name ? "active" : ""}>＋ New report</a></div>
        <div data-area="HR & Payroll"><h3><Icon name="users" size={18} /><span>HR & People</span></h3>
          {canUseHr360 && types.some((t) => t.name === "Employee") && <><a {...shortcutLink("#/hr/employee")} className={route.kind === "hr-employee" ? "active" : ""}>Employee 360°</a><a {...shortcutLink("#/hr/leave")} className={route.kind === "hr-leave" ? "active" : ""}>Leave Management Centre</a><a {...shortcutLink("#/hr/governance")} className={route.kind === "hr-governance" ? "active" : ""}>Handover & Policy Governance</a><a {...shortcutLink("#/app/Employee")} className={route.kind === "app" && route.doctype === "Employee" ? "active" : ""}>Employee Register</a></>}
          {canUseHrSelfService && <a {...shortcutLink("#/hr/me")} className={route.kind === "hr-self-service" ? "active" : ""}>My HR Services</a>}
          <a {...shortcutLink("#/hr/performance")} className={route.kind === "hr-performance" ? "active" : ""}>My Performance</a><a {...shortcutLink("#/hr/team-performance")} className={route.kind === "hr-team-performance" ? "active" : ""}>Team Performance</a>
          {hrTypes.map((t) => <a key={t.name} {...shortcutLink(`#/app/${encodeURIComponent(t.name)}`)} className={route.doctype === t.name ? "active" : ""}>{t.name}</a>)}</div>
        <div data-area="Finance"><h3><Icon name="chart" size={18} /><span>Centres &amp; Reporting</span></h3>{mode === "password" && <>
          <a {...shortcutLink("#/bank-reconciliation")} className={route.kind === "bank-reconciliation" ? "active" : ""}>Bank Reconciliation</a>
          <a {...shortcutLink("#/budgets")} className={route.kind === "budgets" ? "active" : ""}>Budget Workbench</a>
          {types.some(t => t.name === "Investment") && <a {...shortcutLink("#/investments")} className={route.kind === "investments" ? "active" : ""}>Investment Portfolio</a>}
          <a {...shortcutLink("#/controls-check")} className={route.kind === "controls-check" ? "active" : ""}>Receivables &amp; Payables Check</a>
          {types.some(t => t.name === "Account Ledger Record") && <a {...shortcutLink("#/gl-review")} className={route.kind === "gl-review" ? "active" : ""}>General Ledger Review</a>}
          <a {...shortcutLink("#/finance/requests")} className={route.kind === "finance-requests" ? "active" : ""}>Finance eRequest Review</a>
          <a {...shortcutLink("#/finance/me")} className={route.kind === "finance-me" ? "active" : ""}>My Finance Requests</a>
          <a {...shortcutLink("#/financial-reports")} className={route.kind === "financial-layouts" ? "active" : ""}>Financial Report Designer</a>
          <a {...shortcutLink("#/financial-control")} className={route.kind === "financial-control" ? "active" : ""}>Financial Control Centre</a>
          <a {...shortcutLink("#/financial-centre")} className={route.kind === "financial-centre" ? "active" : ""}>Financial Reporting Centre</a>
          {types.some(t => t.name === "Consolidation Group") && <a {...shortcutLink("#/consolidation")} className={route.kind === "consolidation" ? "active" : ""}>Consolidation Centre</a>}
        </>}</div>
        {types.some(t => t.name === "Tax Rule") && <div data-area="Tax"><h3><Icon name="layers" size={18} /><span>Tax Centre</span></h3><a {...shortcutLink("#/tax-centre")} className={route.kind === "tax-centre" ? "active" : ""}>Tax Management Centre</a></div>}
        {types.some(t => t.name === "Financing Facility") && <div data-area="Treasury & Investments"><h3><Icon name="layers" size={18} /><span>Treasury Centre</span></h3><a {...shortcutLink("#/treasury-centre")} className={route.kind === "treasury-centre" ? "active" : ""}>Debt &amp; Treasury Centre</a></div>}

        {[...new Set(reports.map(r => { const t = types.find(t => t.name === r.ref_doctype); return t && isHrType(t) ? "HR & People" : r.module || "Other"; }))].sort().map(m => <div data-area={navigationArea(m)} key={`reports-${m}`}><h3><Icon name="chart" size={18} /><span>{m} · Reports</span></h3>{reports.filter(r => { const t = types.find(t => t.name === r.ref_doctype); return (t && isHrType(t) ? "HR & People" : r.module || "Other") === m; }).map(r => <a key={r.name} {...shortcutLink(`#/report/${encodeURIComponent(r.name)}`)} className={route.kind === "report" && route.name === r.name ? "active" : ""}>{r.name}</a>)}</div>)}
        {savedReports.length > 0 && (
          <div data-area="Framework"><h3><Icon name="bookmark" size={18} /><span>My reports</span></h3>
            {savedReports.map((r) => <a key={r.id} {...shortcutLink(`#/builder/${encodeURIComponent(r.id)}`)} className={route.kind === "builder" && route.name === r.id ? "active" : ""}>{r.name}{r.shared ? " ·" : ""}</a>)}</div>
        )}
        {branding?.branding.navigation.map((group, gi) => (
          <div key={`${group.label}-${gi}`}>
            <h3><Icon name="layers" size={18} /><span>{group.label}</span></h3>
            {group.items.filter(item => types.some(t => t.name === item.doctype)).map(item => (
              <a key={item.doctype} {...shortcutLink(`#/app/${encodeURIComponent(item.doctype)}`)} className={route.doctype === item.doctype ? "active" : ""}>{item.icon ? <Icon name={item.icon as IconName} size={14} /> : null}{item.label || item.doctype}</a>
            ))}
          </div>
        ))}
        {modules.map((m) => (
          <div data-area={navigationArea(m)} key={m}>
            <h3><Icon name="layers" size={18} /><span>{m}</span></h3>
            {m === "Projects" && <a {...shortcutLink("#/hub/projects")} className={route.kind === "hub" && route.name === "projects" ? "active" : ""}>Projects Hub</a>}
            {unlistedTypes.filter((t) => groupOf(t) === m).map((t) => (
              <a key={t.name} {...shortcutLink(`#/app/${encodeURIComponent(t.name)}`)} className={route.doctype === t.name ? "active" : ""}>{t.name}</a>
            ))}
          </div>
        ))}
        </NavigationAreas>
        <a {...shortcutLink("#/applications")} className="nav-configure">Configure Features <Icon name="right" size={14} /></a>
        </>}
      </aside>
      <main>
        <div className="topbar">
          {mode === "password" && profile && <CompanySwitcher companies={profile.companies} activeId={companyId} onRefresh={async () => { const context = lookupContext(); const fresh = await auth.me(); if (lookupContext() !== context) throw new Error("The session changed. Reopen the company selector."); if (JSON.stringify(fresh) !== JSON.stringify(profile)) applyProfile(fresh); }} defaultId={profile.default_company ?? null} onSwitch={chooseCompany} onDefault={makeDefault} />}
          <span className="grow" />
          <SearchBox />
          <a className="icon-btn guide-btn" href="#/welcome" aria-label="Welcome and guide" title="Welcome and guide"><Icon name="book" /></a>
          <NotificationBell />
          <WelcomeGate />
          {theme && <AppearanceMenu theme={theme} />}
          <span>{identity}{mode === "developer" && <span className="muted"> ({getSession()?.roles})</span>}</span>
          <SignatureButton />
          <AskHost />
          <button className="link" type="button" onClick={signOut}>Sign out</button>
        </div>
        {catalogue === "failed" && <div className="panel" role="alert">Some navigation or analytics could not be loaded{catalogueIssues.length ? ` (${catalogueIssues.join("; ")})` : ""}. <button className="rbtn" type="button" onClick={() => setCatalogueRevision(n => n + 1)}>Retry catalogue</button></div>}
        <Suspense fallback={<div className="panel">Loading…</div>}>
        {toasts.map((t) => <div key={t.id} className={`toast toast-${t.indicator}`} role="status">{t.message}</div>)}
        <div key={`${companyId}-${epoch}`}>
          {route.kind === "platform" && profile?.user.is_platform_admin && <PlatformCompanies />}
          {route.kind === "hr-employee" && canUseHr360 && <Employee360 employeeName={route.name} />}
          {route.kind === "hr-leave" && canUseHr360 && <LeaveManagementCentre canSubmit={canSubmitHrLeave} />}
          {route.kind === "applications" && <ApplicationAreas catalogueTypes={types} catalogueReports={reports} catalogueLoading={catalogue === "loading"} />}
          {route.kind === "visualisation" && <VisualisationCentre key={route.name} catalogue={catalogue} module={visualArea} report={route.query.report} initial={Object.fromEntries(Object.entries(route.query).filter(([k])=>k==="from_date"||k==="to_date"||(visualArea?.id==="schoolone"&&["school","academic_session","academic_term","campus","school_class","as_of"].includes(k))))}/>}
          {route.kind === "hub" && <AppHub types={types} reports={reports} hubId={route.name} definitions={hubDefinitions} />}
          {route.kind === "recruitment" && <RecruitmentCentre />}
          {route.kind === "bank-reconciliation" && <BankReconciliationCentre />}
          {route.kind === "budgets" && <BudgetWorkbench name={route.name} />}
          {route.kind === "portal-access" && <PortalAccess />}
          {route.kind === "people" && <PeopleAccess />}
          {route.kind === "controls-check" && <ControlsCheck />}
          {route.kind === "merge-records" && <MergeRecords initialDoctype={route.query.doctype} />}
          {route.kind === "system-health" && <SystemHealth />}
          {route.kind === "todo" && <TodoList />}
          {route.kind === "financial-control" && <FinancialControlCentre />}
          {route.kind === "investments" && <InvestmentPortfolio />}
          {route.kind === "support" && <SupportDesk />}
          {route.kind === "broadcasts" && <BroadcastCentre />}
          {route.kind === "consolidation" && (types.some(t => t.name === "Consolidation Group") ? <ConsolidationCentre /> : <div className="panel error" role="alert">Consolidation is not available to your account.</div>)}
          {route.kind === "governance" && (types.some(t => t.name === "Board") ? <GovernanceCentre page={route.name} /> : <div className="panel error" role="alert">Velora Governance is not available to your account.</div>)}
          {route.kind === "gl-review" && <GlReview />}
          {route.kind === "shortcuts" && <ShortcutHub types={types} reports={reports} hubs={hubList} roles={mode === "developer" ? developerRoles : activeCompanyRoles} />}
          {route.kind === "operational-centre" && <OperationalCentre />}
          {route.kind === "treasury-centre" && (types.some(t => t.name === "Financing Facility") ? <TreasuryCentre /> : <div className="panel error" role="alert">Debt and Treasury is not available to your account.</div>)}
          {route.kind === "tax-centre" && (types.some(t => t.name === "Tax Rule") ? <TaxCentre /> : <div className="panel error" role="alert">Tax Management is not available to your account.</div>)}
          {route.kind === "finance-requests" && <FinanceRequestsCentre mode="finance" />}
          {route.kind === "finance-me" && <FinanceRequestsCentre mode="employee" />}
          {route.kind === "hr-governance" && canUseHr360 && <HRGovernanceCentre />}
          {route.kind === "hr-governance" && !canUseHr360 && <div className="panel error" role="alert">You do not have permission to access HR Governance.</div>}
          {route.kind === "hr-leave" && !canUseHr360 && <div className="panel error" role="alert">You do not have permission to access Leave Management.</div>}
          {route.kind === "hr-performance" && <PerformancePortal />}
          {route.kind === "hr-team-performance" && <PerformancePortal manager />}
          {route.kind === "hr-training" && <TrainingCentre />}
          {route.kind === "hr-self-service" && canUseHrSelfService && <EmployeeSelfService />}
          {route.kind === "hr-self-service" && !canUseHrSelfService && <div className="panel error" role="alert">You do not have permission to access Employee Self-Service.</div>}
          {route.kind === "hr-employee" && !canUseHr360 && <div className="panel error" role="alert">You do not have permission to access the HR Employee 360° workspace.</div>}
          {route.kind === "files" && profile?.user.is_platform_admin && <ServerConsole initialPath={route.query.path ?? ""} initialTab={route.query.tab === "database" ? "database" : "files"} />}
          {route.kind === "publish" && profile?.user.is_platform_admin && <PublishPanel />}
          {route.kind === "updates" && profile?.user.is_platform_admin && <UpdateCentre />}
          {route.kind === "migration" && <DataMigrationPackage />}
          {route.kind === "migration-centre" && <MigrationCentre />}
          {route.kind === "dashboards" && <DashboardPage />}
          {route.kind === "corrections" && <DocumentCorrectionsInbox />}
          {route.kind === "workspaces" && <WorkspaceDesigner />}
          {route.kind === "financial-centre" && <FinancialReportingCentre />}
          {route.kind === "financial-layouts" && <FinancialReportDesigner />}
          {route.kind === "rules" && <RuleStudio />}
          {route.kind === "company-setup" && <CompanySetupPage />}
          {route.kind === "financial-run" && <FinancialReportRun layoutId={route.query.id ?? ""} />}
          {route.kind === "financial-detail" && <FinancialReportDetail query={route.query} />}
          {route.kind === "settings" && route.name === "workflows" && <WorkflowPage />}
          {route.kind === "settings" && route.name === "role-permissions" && <RolePermissionManager />}
          {route.kind === "settings" && route.name === "setup-copy" && <SetupCopyPage />}
          {route.kind === "settings" && route.name === "notifications" && <NotificationAutomationCentre />}
          {route.kind === "ai-studio" && <AIStudio />}
          {route.kind === "settings" && route.name === "print-website" && <PrintWebsitePage />}
          {route.kind === "settings" && route.name === "security" && <SecuritySettings />}
          {route.kind === "settings" && route.name === "branding" && <><BrandingSettings /><PrintBrandingSettings /></>}
          {route.kind === "home" && <WorkspaceLanding />}
          {route.kind === "app" && route.doctype && !route.name && <ListView doctype={route.doctype} query={route.query} />}
          {route.kind === "app" && route.doctype && route.name && <FormView key={`${route.doctype}-${route.name}`} doctype={route.doctype} name={route.name} />}
          {route.kind === "app" && !route.doctype && <div className="panel muted">Choose a DocType or a report from the sidebar.</div>}
          {route.kind === "report" && route.name && <ReportView key={`${route.name}?${JSON.stringify(route.query)}`} name={route.name} initial={route.query} />}
          {route.kind === "builder" && <ReportBuilder key={route.name ?? "new"} id={route.name} />}
          {route.kind === "settings" && route.name === "theme" && <ThemeSettings />}
          {route.kind === "settings" && route.name === "display-format" && <DisplayFormatSettings />}
          {route.kind === "settings" && route.name === "layout" && route.doctype && <LayoutDesigner key={route.doctype} doctype={route.doctype} />}
          {route.kind === "settings" && route.name === "doctype-creator" && <DocTypeCreator />}
          {route.kind === "settings" && route.name === "object-manager" && <ObjectManager />}
          {route.kind === "settings" && route.name === "customize-form" && <CustomizeForm />}
          {route.kind === "settings" && route.name === "developer-studio" && <DeveloperStudio />}
          {route.kind === "notifications" && <NotificationsPage />}
          {route.kind === "activity" && <ActivityCentre />}
          {route.kind === "welcome" && <WelcomePage />}
          {route.kind === "import" && route.doctype && <DataImportPage key={route.doctype} doctype={route.doctype} />}
        </div>
        </Suspense>
      </main>
    </div>
  );
}

function navigationArea(module: string): string {
  const key = module.trim().toLowerCase();
  if (["hr", "hr & people", "payroll", "human resources"].includes(key)) return "HR & Payroll";
  if (["finance", "accounting", "fixed assets", "budgeting"].includes(key)) return "Finance";
  if (["tax", "tax management"].includes(key)) return "Tax";
  if (["treasury", "debt and treasury", "investments", "investment"].includes(key)) return "Treasury & Investments";
  return module;
}
function NavigationAreas({children}: {children: ReactNode}) {
  const groups = new Map<string, ReactNode[]>();
  const standalone: ReactNode[] = [];
  Children.forEach(children, child => {
    if (!isValidElement<{"data-area"?: string}>(child)) return;
    const area = child.props["data-area"];
    if (!area) { standalone.push(child); return; }
    if (!groups.has(area)) groups.set(area, []);
    groups.get(area)!.push(child);
  });
  return <>{standalone.map((child, i) => <div className="nav-standalone" key={i}>{child}</div>)}{Array.from(groups, ([area, entries]) => <details className="nav-area" key={area}><summary>{area}</summary>{entries}</details>)}</>;
}
