"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import {
  ArrowDown,
  Braces,
  Bug,
  ChevronDown,
  Compass,
  FlaskConical,
  FolderGit2,
  FolderTree,
  GitBranch,
  LoaderCircle,
  Menu,
  Palette,
  PanelRight,
  Type,
  X,
} from "lucide-react";
import { actionsFor, questionFor } from "./actions";
import { ApiError, message, type Api } from "./api";
import { IconButton } from "./button";
import { Composer, type Attachment } from "./composer";
import { Bubble } from "./activity";
import { ConsentSheet } from "./consent";
import { short } from "./format";
import { Grip } from "./grip";
import { Inspector, type Tab } from "./inspector";
import { Mark } from "./mark";
import { BranchSheet, RepoSheet } from "./pickers";
import { Settings } from "./settings";
import { useConfirm } from "./sheet";
import { MissionRow, Sidebar, withLive } from "./sidebar";
import { Thread } from "./thread";
import { active, type Connection, type Studio as Data } from "./types";
import { useJob } from "./use-job";
import { useDesktop, useOnline, type Theme } from "./use-screen";

type Idea = [icon: typeof Type, name: string, prompt: string, ask: boolean];
const demoIdeas: Idea[] = [
  [Type, "Modifier le titre", "Remplace Bonjour par Bienvenue", false],
  [Palette, "Changer le fond", "Remplace #fff7ed par #e0f2fe", false],
  [
    Braces,
    "Ajuster le texte",
    "Remplace Mon premier projet par Créé avec Kodo",
    false,
  ],
];
const ideas: Idea[] = [
  [
    Compass,
    "Comprendre le projet",
    "Explique l’architecture de ce projet et ses points d’entrée.",
    true,
  ],
  [Bug, "Corriger un bug", "Corrige ce bug : ", false],
  [
    FlaskConical,
    "Ajouter des tests",
    "Ajoute des tests pour la logique la moins couverte, sans changer son comportement.",
    false,
  ],
];
const missionInUrl = () => {
  const id = new URLSearchParams(location.search).get("job") || "";
  return /^[a-f0-9]{32}$/.test(id) ? id : "";
};
const defaultBranch = (list: string[] = []) =>
  ["main", "master"].find((b) => list.includes(b)) || list[0] || "";

export function Studio({
  api,
  client,
  session,
  theme,
  light,
  setTheme,
  showStatus,
}: {
  api: Api;
  client: SupabaseClient | null;
  session: Session | null;
  theme: Theme;
  light: boolean;
  setTheme: (t: Theme) => void;
  showStatus: () => void;
}) {
  const desktop = useDesktop();
  const online = useOnline();
  const { confirm, element: confirmation } = useConfirm();
  const [data, setData] = useState<Data>();
  const [offline, setOffline] = useState(false);
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("");
  const [branches, setBranches] = useState<Record<string, string[]>>({});
  const [branchError, setBranchError] = useState("");
  const [id, setId] = useState(missionInUrl);
  const [prompt, setPrompt] = useState("");
  const [ask, setAsk] = useState(false);
  const [file, setFile] = useState<Attachment>();
  const [services, setServices] = useState<string[]>([]);
  const [error, setError] = useState("");
  // Name of the request in flight, so only its button spins.
  const [pending, setPending] = useState("");
  // Prompt shown optimistically until the server returns the mission.
  const [sent, setSent] = useState("");
  const [sheet, setSheet] = useState<"" | "repo" | "branch" | "settings">("");
  const [consent, setConsent] = useState<{
    repo: string;
    settle: (ok: boolean) => void;
  }>();
  const [drawer, setDrawer] = useState(false);
  const [sidebar, setSidebar] = useState(true);
  const [panel, setPanel] = useState(false);
  const [tab, setTab] = useState<Tab>("files");
  const [focus, setFocus] = useState("");
  const [sideWidth, setSideWidth] = useState(270);
  const [panelWidth, setPanelWidth] = useState(520);
  const [away, setAway] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const project = data?.projects[repo];
  const demo = data?.demo;
  const user = session?.user.email || "";
  const fail = useCallback((e: unknown) => setError(message(e)), []);

  const refresh = useCallback(async () => {
    try {
      const next: Data = await api.get("/studio");
      setData(next);
      setOffline(false);
      return next;
    } catch (e) {
      if (e instanceof ApiError) setError(e.message);
      setOffline(true);
    }
  }, [api]);
  const { job, lost, reconnect } = useJob(api, id, {
    onJob(next) {
      setSent("");
      setRepo(next.repo);
      setBranch(next.branch);
    },
    onSettled: refresh,
    onError(e) {
      setSent("");
      fail(e);
    },
  });
  const running = active(job?.state);
  const missions = withLive(data?.history, job);
  const working = missions.some((x) => active(x.state));

  const loadBranches = useCallback(
    async (of: string) => {
      setBranchError("");
      try {
        const list: string[] = (
          await api.get("/repos/branches?repo=" + encodeURIComponent(of))
        ).branches;
        setBranches((old) => ({ ...old, [of]: list }));
        return list;
      } catch (e) {
        setBranchError(message(e));
      }
    },
    [api],
  );
  function selectRepo(next: string, from = data) {
    setRepo(next);
    setServices([]);
    const known = branches[next] || from?.projects[next]?.branches || [];
    setBranch(defaultBranch(known));
    if (!next) return;
    localStorage.repo = next;
    if (!known.length)
      loadBranches(next).then((list) =>
        setBranch((b) => b || defaultBranch(list)),
      );
  }
  const firstRepo = (from: Data) =>
    localStorage.repo in from.projects
      ? localStorage.repo
      : Object.keys(from.projects)[0] || "";

  useEffect(() => {
    refresh().then((d) => {
      if (d && !missionInUrl()) selectRepo(firstRepo(d), d);
    });
  }, [refresh]);
  useEffect(() => {
    // A light poll while something runs keeps the mission list true.
    const visible = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", visible);
    window.addEventListener("online", refresh);
    const timer = working ? setInterval(visible, 20000) : undefined;
    return () => {
      document.removeEventListener("visibilitychange", visible);
      window.removeEventListener("online", refresh);
      clearInterval(timer);
    };
  }, [refresh, working]);
  useEffect(() => {
    if ("serviceWorker" in navigator && location.protocol !== "capacitor:")
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    const back = () => show(missionInUrl());
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  useEffect(() => {
    const node = scroll.current;
    if (node && pinned.current) node.scrollTop = node.scrollHeight;
  }, [job, sent]);

  function show(next: string) {
    setError("");
    setSent("");
    setId(next);
    setPrompt("");
    setFile(undefined);
    setServices([]);
    setFocus("");
    setTab(next ? "diff" : "files");
    setPanel(false);
    setDrawer(false);
    setAway(false);
    pinned.current = true;
  }
  function open(next = "") {
    show(next);
    history.pushState(null, "", next ? "/?job=" + next : "/");
    if (next) return;
    if (!repo && data) selectRepo(firstRepo(data));
    if (desktop) box.current?.focus();
  }
  function inspect(next: Tab, path = "") {
    setFocus(path);
    setTab(next);
    setPanel(true);
  }
  /** Leave the open mission but keep what the user was typing. */
  function change(apply: () => void) {
    const draft = prompt;
    setSheet("");
    if (id) open();
    setPanel(false);
    setPrompt(draft);
    apply();
  }
  const askConsent = (of: string) =>
    new Promise<boolean>((resolve) =>
      setConsent({
        repo: of,
        async settle(ok) {
          if (ok) {
            setPending("consent");
            try {
              await api.post("/consent", { repo: of, share: true });
              await refresh();
            } catch (e) {
              fail(e);
              ok = false;
            }
            setPending("");
          }
          setConsent(undefined);
          resolve(ok);
        },
      }),
    );
  /** Run a request; if the server wants consent first, ask then try once more. */
  async function call(name: string, of: string, path: string, body: unknown) {
    setError("");
    setPending(name);
    try {
      return await api.post(path, body);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 412)) throw e;
      setPending("");
      if (!(await askConsent(of))) return null;
      setPending(name);
      return await api.post(path, body);
    } finally {
      setPending("");
    }
  }
  async function send() {
    if (!ready) return;
    if (project && !demo && !project.shared && !(await askConsent(repo)))
      return;
    const text = prompt;
    pinned.current = true;
    if (steerable) {
      setPrompt("");
      try {
        await call("send", repo, `/jobs/${id}/message`, { text });
        reconnect();
        return;
      } catch (e) {
        // It has just ended: the message becomes the next mission.
        if (!(e instanceof ApiError && e.status === 409)) {
          setPrompt(text);
          return fail(e);
        }
      }
    }
    setSent(text);
    setPrompt("");
    try {
      const r = await call("send", repo, "/jobs", {
        repo,
        branch,
        prompt: text,
        ask,
        parent: job && job.repo === repo && job.branch === branch ? id : "",
        services,
        attachment: file?.body || "",
      });
      if (r) {
        open(r.id);
        setSent(text);
        refresh();
        return;
      }
    } catch (e) {
      fail(e);
    }
    setSent("");
    setPrompt(text);
  }
  async function act(action: string) {
    if (!job || pending) return;
    const question = questionFor(action, job, demo);
    if (question && !(await confirm(question))) return;
    try {
      const r = await call(action, job.repo, `/jobs/${id}/${action}`, {});
      if (!r) return;
      if (r.id && r.id !== id) open(r.id);
      else reconnect();
      refresh();
    } catch (e) {
      fail(e);
    }
  }
  /** Settings actions report errors in the page, behind the sheet. */
  async function setting(work: () => Promise<unknown>) {
    try {
      await work();
      await refresh();
    } catch (e) {
      setSheet("");
      if (e instanceof DOMException && e.name === "NotAllowedError")
        setError(
          "Notifications refusées par le navigateur. Autorisez-les dans ses réglages.",
        );
      else fail(e);
    }
  }
  async function revoke(of: string) {
    const ok = await confirm({
      title: "Révoquer l’accès de Gemini ?",
      body: `Kodo ne pourra plus lancer de mission sur ${of} sans votre accord. Les extraits déjà envoyés ne peuvent pas être rappelés.`,
      action: "Révoquer",
      danger: true,
    });
    if (ok)
      await setting(() => api.post("/consent", { repo: of, share: false }));
  }
  const togglePush = () =>
    setting(async () => {
      const reg = await navigator.serviceWorker.ready;
      if (data?.subscribed) {
        await (await reg.pushManager.getSubscription())?.unsubscribe();
        return api.post("/push", {});
      }
      const key = data!.push.replace(/-/g, "+").replace(/_/g, "/");
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: Uint8Array.from(atob(key), (c) =>
          c.charCodeAt(0),
        ),
      });
      return api.post("/push", sub.toJSON());
    });
  const connect = (c: Connection, form: FormData, off = false) =>
    setting(async () => {
      await api.post("/connections", {
        name: c.name,
        repo,
        url: form.get("url") || c.url,
        token: form.get("token") || "",
        disconnect: off,
      });
      setServices([]);
    });

  const stoppable = !!job && actionsFor(job).some((a) => a.id === "stop");
  /** The agent reads what is written now before its next turn. */
  const steerable =
    !demo &&
    !!job &&
    !job.rollback &&
    ["queued", "resuming", "running"].includes(job.state);
  const ready =
    !!repo &&
    !!branch &&
    !pending &&
    (!running || steerable) &&
    online &&
    prompt.trim().length >= (steerable ? 1 : 3);
  const side = (
    <Sidebar
      {...{ data, job, id, user, open }}
      settings={() => {
        setDrawer(false);
        setSheet("settings");
      }}
      close={() => (desktop ? setSidebar(false) : setDrawer(false))}
      modal={!desktop}
    />
  );
  const inspector = (
    <Inspector
      {...{ api, job, repo, branch, tab, setTab, focus, light, desktop }}
      semantic={!!data?.semantic}
      close={() => setPanel(false)}
    />
  );
  const current = missions.filter(
    (x) => active(x.state) || ["review", "paused"].includes(x.state),
  );
  const link = !online || lost || offline;
  return (
    <main
      className="app"
      style={
        {
          "--side": sideWidth + "px",
          "--right": panelWidth + "px",
        } as React.CSSProperties
      }
    >
      {desktop && sidebar && (
        <aside className="side">
          {side}
          <Grip
            label="Largeur du menu"
            value={sideWidth}
            min={220}
            max={380}
            sign={1}
            change={setSideWidth}
          />
        </aside>
      )}
      {!desktop && (
        <Dialog.Root open={drawer} onOpenChange={setDrawer}>
          <Dialog.Portal>
            <Dialog.Overlay className="shade" />
            <Dialog.Content
              className="side drawer"
              aria-describedby={undefined}
              onOpenAutoFocus={(e) => {
                // Do not pop the keyboard up on the search field.
                e.preventDefault();
                (e.currentTarget as HTMLElement).focus();
              }}
            >
              <Dialog.Title className="sr">Menu</Dialog.Title>
              {side}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      <section className="canvas">
        <header>
          {(!desktop || !sidebar) && (
            <IconButton
              label="Menu"
              className={working ? "busy" : ""}
              onClick={() => (desktop ? setSidebar(true) : setDrawer(true))}
            >
              <Menu />
            </IconButton>
          )}
          <button
            type="button"
            className="pick"
            aria-label={"Dépôt : " + (repo || "aucun")}
            onClick={() => setSheet("repo")}
          >
            <FolderGit2 />
            <span>{repo ? short(repo) : data ? "Aucun dépôt" : "Dépôt"}</span>
            <ChevronDown />
          </button>
          {repo && (
            <button
              type="button"
              className="pick branch"
              aria-label={"Branche : " + (branch || "à choisir")}
              onClick={() => {
                setSheet("branch");
                if (!branches[repo]) loadBranches(repo);
              }}
            >
              <GitBranch />
              <span>{branch || "Branche"}</span>
              <ChevronDown />
            </button>
          )}
          <span className="grow" />
          {(link || demo) && (
            <span className={"badge" + (link ? " lost" : "")} role="status">
              {link ? (online ? "Reconnexion…" : "Hors ligne") : "Démo locale"}
            </span>
          )}
          {repo && (
            <IconButton
              label={
                job
                  ? "Diff, fichiers, graphe et terminal"
                  : "Explorer les fichiers"
              }
              aria-expanded={panel}
              onClick={() =>
                panel ? setPanel(false) : inspect(job ? tab : "files")
              }
            >
              {job ? <PanelRight /> : <FolderTree />}
            </IconButton>
          )}
        </header>
        {error && (
          <div role="alert" className="banner">
            <span>{error}</span>
            <IconButton label="Masquer" onClick={() => setError("")}>
              <X />
            </IconButton>
          </div>
        )}
        <div className="workspace">
          <article className={id || sent ? "session" : "home"}>
            <div
              className="scroll"
              ref={scroll}
              onScroll={(e) => {
                const n = e.currentTarget;
                pinned.current =
                  n.scrollHeight - n.scrollTop - n.clientHeight < 90;
                setAway(!pinned.current);
              }}
            >
              {job && !sent ? (
                <Thread
                  key={job.id}
                  job={job}
                  project={data?.projects[job.repo]}
                  demo={demo}
                  lost={lost || !online}
                  pending={pending}
                  act={act}
                  showDiff={(path) => inspect("diff", path)}
                />
              ) : sent ? (
                <div className="thread">
                  <Bubble>{sent}</Bubble>
                  <p className="loading" role="status">
                    <LoaderCircle className="spin" />
                    {id ? "Mission créée, ouverture…" : "Envoi…"}
                  </p>
                </div>
              ) : id ? (
                !error && (
                  <p className="loading" role="status">
                    <LoaderCircle className="spin" /> Ouverture de la mission…
                  </p>
                )
              ) : (
                <section className="intro">
                  <Mark size={44} />
                  <h1>
                    Que voulez-vous changer
                    {repo && (
                      <>
                        {" dans "}
                        <em>{short(repo)}</em>
                      </>
                    )}
                    {" ?"}
                  </h1>
                  {data && !Object.keys(data.projects).length && (
                    <p className="hint">
                      Aucun dépôt autorisé pour l’instant.{" "}
                      {data.github_app && (
                        <a
                          href={data.github_app}
                          target="_blank"
                          rel="noreferrer noopener"
                        >
                          Autoriser un dépôt GitHub
                        </a>
                      )}
                    </p>
                  )}
                  {current.length > 0 && (
                    <div className="current">
                      <h2>À suivre</h2>
                      {current.slice(0, 3).map((x) => (
                        <MissionRow
                          key={x.id}
                          mission={x}
                          open={() => open(x.id)}
                        />
                      ))}
                    </div>
                  )}
                </section>
              )}
            </div>
            <div className="dock">
              {away && id && (
                <IconButton
                  label="Aller au dernier message"
                  className="toEnd"
                  onClick={() => {
                    const n = scroll.current;
                    n?.scrollTo({ top: n.scrollHeight });
                  }}
                >
                  <ArrowDown />
                </IconButton>
              )}
              {!id && !sent && !prompt && repo && (
                <div className="ideas">
                  {(demo ? demoIdeas : ideas).map(
                    ([Icon, name, text, question]) => (
                      <button
                        type="button"
                        key={name}
                        onClick={() => {
                          setPrompt(text);
                          setAsk(question);
                          box.current?.focus();
                        }}
                      >
                        <Icon />
                        {name}
                      </button>
                    ),
                  )}
                </div>
              )}
              <Composer
                {...{
                  api,
                  prompt,
                  setPrompt,
                  ask,
                  setAsk,
                  file,
                  setFile,
                  services,
                  setServices,
                  demo,
                  running,
                  ready,
                  send,
                  confirm,
                  fail,
                  box,
                }}
                connections={project?.connections || []}
                pending={!!pending}
                stoppable={stoppable}
                steerable={steerable}
                stop={() => act("stop")}
                continues={
                  job?.state === "review"
                    ? "Ajuster ce brouillon"
                    : job?.state === "pr_open"
                      ? "Ajuster cette PR"
                      : ""
                }
              />
              {!id && !sent && project && (
                <p className="under">
                  {demo
                    ? "Démonstration : dépôt Git local, sans appel à une IA."
                    : "Rien n’est publié sans votre validation." +
                      (project.can_run
                        ? ""
                        : " Les tests de ce dépôt ne peuvent pas être exécutés ici.")}
                </p>
              )}
            </div>
          </article>
          {desktop && panel && (
            <section className="inspector" aria-label="Panneau de travail">
              <Grip
                label="Largeur du panneau"
                value={panelWidth}
                min={340}
                max={900}
                sign={-1}
                change={setPanelWidth}
              />
              {inspector}
            </section>
          )}
        </div>
      </section>
      {!desktop && (
        <Dialog.Root open={panel} onOpenChange={setPanel}>
          <Dialog.Portal>
            <Dialog.Content
              className="inspector full"
              aria-describedby={undefined}
              onOpenAutoFocus={(e) => {
                e.preventDefault();
                (e.currentTarget as HTMLElement).focus();
              }}
              onEscapeKeyDown={(e) => {
                // Escape closes the node detail first.
                if (document.querySelector(".nodeSheet")) e.preventDefault();
              }}
            >
              <Dialog.Title className="sr">Panneau de travail</Dialog.Title>
              {inspector}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {sheet === "repo" && (
        <RepoSheet
          data={data}
          repo={repo}
          close={() => setSheet("")}
          pick={(next) => change(() => selectRepo(next))}
        />
      )}
      {sheet === "branch" && (
        <BranchSheet
          repo={repo}
          branch={branch}
          branches={branches[repo]}
          error={branchError}
          retry={() => loadBranches(repo)}
          close={() => setSheet("")}
          pick={(next) => change(() => setBranch(next))}
        />
      )}
      {sheet === "settings" && (
        <Settings
          {...{
            api,
            data,
            repo,
            project,
            user,
            theme,
            setTheme,
            revoke,
            connect,
            togglePush,
            showStatus,
          }}
          signOut={client ? () => void client.auth.signOut() : undefined}
          close={() => setSheet("")}
        />
      )}
      {consent && (
        <ConsentSheet
          repo={consent.repo}
          pending={pending === "consent"}
          settle={consent.settle}
        />
      )}
      {confirmation}
    </main>
  );
}
