"use client";
import {
  useState,
  useEffect,
  useRef,
  Fragment,
  type PointerEvent,
} from "react";
import {
  createClient,
  type Session,
  type SupabaseClient,
} from "@supabase/supabase-js";
import { motion } from "framer-motion";
import dynamic from "next/dynamic";
import * as Dialog from "@radix-ui/react-dialog";
import {
  ArrowUp,
  PanelLeft,
  PanelRight,
  Plus,
  FolderGit2,
  GitBranch,
  ChevronDown,
  Paperclip,
  Settings2,
  Terminal,
  FileCode2,
  GitCompare,
  Monitor,
  X,
  Check,
  Box,
  SquarePen,
  Braces,
  Type,
  Palette,
  ShieldCheck,
  Cpu,
  MessageSquare,
  Mic,
  Moon,
  Sun,
  Plug,
  Network,
  Bell,
  AudioLines,
  PanelTop,
  Menu,
  ChevronRight,
  Workflow,
} from "lucide-react";
import { Button } from "./button";
import { Connect } from "./connect";
import {
  labels,
  active,
  type Studio,
  type Job,
  type Connection,
  type Status,
} from "./types";
const Graph = dynamic(() => import("./graph"), { ssr: false });
const Code = dynamic(() => import("./code"), { ssr: false });
const Console = dynamic(() => import("./terminal"), { ssr: false });
const base = process.env.NEXT_PUBLIC_NATIVE_ORIGIN || "";
const clients = new Map<string, SupabaseClient>();
function supabase(url?: string, key?: string) {
  url ||= process.env.NEXT_PUBLIC_SUPABASE_URL;
  key ||=
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ||
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) return null;
  if (!clients.has(url)) clients.set(url, createClient(url, key));
  return clients.get(url)!;
}
// Render model text as React nodes, never as executable HTML.
function Answer({ value }: { value: string }) {
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const inline = (line: string) => line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part,i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2,-2)}</strong> :
    part.startsWith("`") && part.endsWith("`") ? <code key={i}>{part.slice(1,-1)}</code> : part);
  const cells = (line:string) => line.trim().replace(/^\||\|$/g,"").split("|").map(c=>c.trim());
  const separator = (line:string) => /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.includes("---");
  const nodes: React.ReactNode[] = [];
  const lines = value.split("\n");
  const tasks = lines.map((line,i)=>({line,i})).filter(({line})=>/^\s*[-*]\s+\[[ xX]\]/.test(line));
  for(let i=0;i<lines.length;i++){
    const line=lines[i], key=i;
    if(!line.trim()) continue;
    if(line.startsWith("```")){
      const code:string[]=[]; const lang=line.slice(3).trim();
      while(++i<lines.length && !lines[i].startsWith("```")) code.push(lines[i]);
      if(lang==="flow" && code.length>0 && code.length<=20){
        nodes.push(<figure className="answerFlow" key={key} aria-label="Architecture">{code.filter(x=>x.trim()).map((step,n)=><Fragment key={n}>{n>0&&<span aria-hidden="true">↓</span>}<div>{inline(step.trim())}</div></Fragment>)}</figure>);continue;
      }
      if(lang==="chart"){
        try{
          const data:unknown=JSON.parse(code.join("\n"));
          if(Array.isArray(data)&&data.length>0&&data.length<=20&&data.every(x=>x&&typeof x.label==="string"&&typeof x.value==="number"&&Number.isFinite(x.value)&&x.value>=0)){
            const max=Math.max(1,...data.map(x=>x.value));
            nodes.push(<figure className="answerChart" key={key} aria-label="Graphique à barres">{data.map((x,n)=><div key={n} title={x.label+": "+x.value}><span>{x.label}</span><div className="chartTrack"><div style={{width:(100*x.value/max)+"%"}}/></div><strong>{x.value}</strong></div>)}</figure>);continue;
          }
        }catch{/* Invalid chart remains readable as code. */}
      }
      nodes.push(<div className="answerCode" key={key}><div><small>{lang || "Code"}</small><button onClick={()=>navigator.clipboard.writeText(code.join("\n")).catch(()=>{})}>Copier</button></div><pre><code>{code.join("\n")}</code></pre></div>);continue;
    }
    if(line.includes("|") && i+1<lines.length && separator(lines[i+1])){
      const headers=cells(line), rows:string[][]=[]; i++;
      while(i+1<lines.length && lines[i+1].trim().includes("|")) rows.push(cells(lines[++i]));
      nodes.push(<div className="answerTable" key={key}><table><thead><tr>{headers.map((h,n)=><th key={n}>{inline(h)}</th>)}</tr></thead><tbody>{rows.map((row,n)=><tr key={n}>{headers.map((_,c)=><td key={c}>{inline(row[c]||"")}</td>)}</tr>)}</tbody></table></div>);continue;
    }
    const task=line.match(/^\s*[-*]\s+\[([ xX])\]\s+(.+)/);
    if(task){ const id=String(key);nodes.push(<label className="answerTask" key={key}><input type="checkbox" checked={checked[id] ?? task[1].toLowerCase()==="x"} onChange={e=>setChecked(old=>({...old,[id]:e.target.checked}))}/><span>{inline(task[2])}</span></label>);continue; }
    const h=line.match(/^#{1,6}\s+(.+)/), bullet=line.match(/^\s*[-*]\s+(.+)/), num=line.match(/^\s*(\d+)\.\s+(.+)/);
    if(h) nodes.push(<h3 key={key}>{inline(h[1])}</h3>);
    else if(bullet||num) nodes.push(<div className="answerBullet" key={key}><span>{num?num[1]+".":"•"}</span><div>{inline(num?num[2]:bullet![1])}</div></div>);
    else nodes.push(<p key={key}>{inline(line)}</p>);
  }
  const done=tasks.filter(({line,i})=>checked[String(i)] ?? /^\s*[-*]\s+\[[xX]\]/.test(line)).length;
  return <div className="answerText">{nodes}{tasks.length>0&&<div className="answerProgress"><small>Checklist personnelle · {done}/{tasks.length}</small><progress value={done} max={tasks.length}/></div>}</div>;
}
const tabs = [
  ["Graphe", Network],
  ["Diff", GitCompare],
  ["Fichiers", FileCode2],
  ["Terminal", Terminal],
  ["Aperçu", Monitor],
] as const;
const examples = [
  [Type, "Modifier le titre", "Remplace Bonjour par Bienvenue"],
  [Palette, "Changer le fond", "Remplace #fff7ed par #e0f2fe"],
  [
    Braces,
    "Ajuster le texte",
    "Remplace Mon premier projet par Créé avec Kodo",
  ],
] as const;
const actions: Record<string, string[][]> = {
  analyzing: [["stop", "Arrêter"]],
  queued: [
    ["pause", "Pause"],
    ["stop", "Arrêter"],
  ],
  running: [
    ["pause", "Pause"],
    ["stop", "Arrêter"],
  ],
  paused: [
    ["resume", "Reprendre"],
    ["stop", "Arrêter"],
  ],
  review: [
    ["approve", "Approuver et publier"],
    ["stop", "Annuler"],
  ],
  pr_open: [["merge", "Fusionner"]],
  merged: [["rollback", "Préparer le revert"]],
  pushed: [["rollback", "Annuler par revert"]],
  failed: [["retry", "Réessayer"]],
  stopped: [["retry", "Réessayer"]],
  interrupted: [["retry", "Réessayer"]],
};
function Mark() {
  return <span className="mark" />;
}
function Select({
  icon: Icon,
  label,
  options,
  value,
  change,
}: {
  icon: typeof Box;
  label: string;
  options: string[];
  value: string;
  change: (v: string) => void;
}) {
  return (
    <label className="pick">
      <Icon />
      <span>{value || label}</span>
      <ChevronDown size={13} />
      <select
        aria-label={label}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        {options.map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
    </label>
  );
}
export default function App() {
  const [auth, login] = useState<Session | null>(null),
    [data, set] = useState<Studio>(),
    [repo, R] = useState(""),
    [branch, B] = useState(""),
    [model, M] = useState(""),
    [prompt, P] = useState(""),
    [file, F] = useState<{ name: string; body: string }>(),
    [err, E] = useState(""),
    [side, S] = useState(false),
    [id, I] = useState(""),
    [job, J] = useState<Job>(),
    [tab, T] = useState(0),
    [filter, Q] = useState(""),
    [query, U] = useState(""),
    [semantic, sem] = useState(false),
    [deploy, D] = useState(""),
    [files, L] = useState<string[]>([]),
    [code, C] = useState(""),
    [pending, W] = useState(false),
    [sendingText, setSendingText] = useState(""),
    [reload, H] = useState(0),
    [light, theme] = useState(false),
    [right, V] = useState(false),
    [center, Z] = useState(true),
    [ask, A] = useState(false),
    [modal, show] = useState(""),
    [network, N] = useState(true),
    [recording, rec] = useState(false),
    [services, enable] = useState<string[]>([]),
    [widths, resize] = useState([245, 430]),
    [status, setStatus] = useState<Status>(),
    [statusErr, setStatusErr] = useState(""),
    [sb, setClient] = useState<SupabaseClient | null>(null),
    [gate, setGate] = useState(false),
    [find, setFind] = useState("");
  const input = useRef<HTMLInputElement>(null),
    box = useRef<HTMLTextAreaElement>(null),
    speech = useRef<{ stop: () => void } | null>(null),
    bottom = useRef<HTMLDivElement>(null);
  const cfg = data?.projects[repo],
    demo = data?.demo;
  function select(k: string, d = data) {
    R(k);
    B(d?.projects[k]?.branches[0] || "");
    M(d?.projects[k]?.models[0] || "");
    enable([]);
  }
  async function request(path: string, body?: unknown, signal?: AbortSignal) {
    const host = base + "/api";
    const raw = body instanceof File;
    const r = await fetch(host + path, {
      headers: {
        ...(body
          ? {
              "Content-Type": raw
                ? "application/octet-stream"
                : "application/json",
            }
          : {}),
        ...(auth ? { Authorization: "Bearer " + auth.access_token } : {}),
      },
      method: body ? "POST" : "GET",
      body: raw ? body : body ? JSON.stringify(body) : undefined,
      signal,
    });
    if (!r.ok) {
      const msg = (await r.json().catch(() => ({}))).detail;
      throw Error(
        typeof msg === "string" ? msg : "Requête refusée (" + r.status + ")",
      );
    }
    return r;
  }
  async function api(path: string, body?: unknown, signal?: AbortSignal) {
    return (await request(path, body, signal)).json();
  }
  function fail(e: unknown) {
    if (e instanceof Error && e.name !== "AbortError")
      E(
        e.message === "Failed to fetch"
          ? "Serveur inaccessible. Vérifiez la connexion."
          : e.message,
      );
  }
  async function check() {
    setStatusErr("");
    try {
      const r = await fetch(base + "/api/status", {
        cache: "no-store",
        signal: AbortSignal.timeout(15000),
      });
      if (!r.ok)
        throw Error(
          (await r.json().catch(() => ({}))).detail ||
            "Serveur Kodo indisponible (" + r.status + ")",
        );
      const st: Status = await r.json();
      setStatus(st);
      setClient(st.demo ? null : supabase(st.auth?.url, st.auth?.anon_key));
    } catch (e) {
      setStatus(undefined);
      setStatusErr(
        e instanceof Error && e.name !== "TimeoutError"
          ? e.message === "Failed to fetch"
            ? "Serveur inaccessible. Vérifiez la connexion."
            : e.message
          : "Le serveur Kodo ne répond pas.",
      );
    }
  }
  function refresh() {
    api("/studio")
      .then((d: Studio) => {
        set(d);
        if (!repo) select(Object.keys(d.projects)[0] || "", d);
      })
      .catch(fail);
  }
  useEffect(() => {
    S(innerWidth >= 920);
    theme(localStorage.theme ? localStorage.theme === "light" : !matchMedia("(prefers-color-scheme: dark)").matches);
    const viewport = () => {
      document.documentElement.style.setProperty(
        "--vh",
        (visualViewport?.height || innerHeight) + "px",
      );
      document.documentElement.style.setProperty(
        "--top",
        (visualViewport?.offsetTop || 0) + "px",
      );
    };
    viewport();
    visualViewport?.addEventListener("resize", viewport);
    visualViewport?.addEventListener("scroll", viewport);
    const offline = () => N(false),
      online = () => {
        N(true);
        E("");
        H((n) => n + 1);
      };
    window.addEventListener("offline", offline);
    window.addEventListener("online", online);
    const fromURL = new URLSearchParams(location.search).get("job");
    if (fromURL && /^[a-f0-9]{32}$/.test(fromURL)) I(fromURL);
    if ("serviceWorker" in navigator && location.protocol !== "capacitor:")
      navigator.serviceWorker.register("/sw.js").catch(fail);
    check();
    return () => {
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", online);
      visualViewport?.removeEventListener("resize", viewport);
      visualViewport?.removeEventListener("scroll", viewport);
    };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = light ? "light" : "dark";
  }, [light]);
  useEffect(() => {
    if (!sb) return login(null);
    sb.auth.getSession().then(({ data }) => login(data.session));
    const sub = sb.auth.onAuthStateChange((_, s) => login(s));
    return () => sub.data.subscription.unsubscribe();
  }, [sb]);
  const locked = gate || !status?.ready || (!status?.demo && (!sb || !auth));
  useEffect(() => {
    if (!locked) refresh();
  }, [locked, auth, reload]);
  useEffect(() => {
    if (!id || locked) return;
    const ctrl = new AbortController();
    async function read() {
      let delay = 700;
      while (!ctrl.signal.aborted) {
        try {
          const r = await request(
            "/jobs/" + id + "/events",
            undefined,
            ctrl.signal,
          );
          const reader = r
            .body!.pipeThrough(new TextDecoderStream())
            .getReader();
          let buf = "",
            last = "";
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buf += value;
            const parts = buf.split("\n\n");
            buf = parts.pop() || "";
            for (const line of parts)
              if (line.startsWith("data: ") && !ctrl.signal.aborted) {
                const j: Job = JSON.parse(line.slice(6));
                last = j.state || "";
                N(true);
                J(j);
                R(j.repo);
                B(j.branch);
                M(j.model || "");
                delay = 700;
              }
          }
          if (last && !active(last)) {
            refresh();
            return;
          }
        } catch (e) {
          if (ctrl.signal.aborted) return;
          if (
            e instanceof Error &&
            !/fetch|network|terminat|load failed/i.test(e.message)
          ) {
            fail(e);
            return;
          }
          N(false);
        }
        await new Promise((r) => setTimeout(r, delay));
        delay = Math.min(10000, delay * 2);
      }
    }
    read();
    return () => ctrl.abort();
  }, [id, reload, auth, locked]);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [job?.state, id]);
  useEffect(() => {
    if (tab !== 2 || !id) return;
    const c = new AbortController();
    const timer = setTimeout(
      () =>
        api(
          "/jobs/" +
            id +
            "/files?q=" +
            encodeURIComponent(query) +
            "&semantic=" +
            semantic,
          undefined,
          c.signal,
        )
          .then((x) => L(x.files || []))
          .catch(fail),
      200,
    );
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [id, query, semantic, tab, job?.state, job?.inspection]);
  function open(i = "") {
    E("");
    D("");
    J(undefined);
    I(i);
    T(0);
    C("");
    L([]);
    U("");
    P("");
    F(undefined);
    enable([]);
    H((n) => n + 1);
    Z(true);
    V(false);
    if (innerWidth < 920) S(false);
    history.replaceState(null, "", i ? "/?job=" + i : "/");
  }
  async function send(action = "") {
    if (pending) return;
    if (
      ["approve", "merge", "approve_auto", "rollback"].includes(action) &&
      !confirm(
        (
          {
            approve: "Publier ce diff et ouvrir une PR ?",
            merge: "Fusionner la PR sur " + branch + " ?",
            approve_auto: "Publier et tenter une fusion protégée ?",
            rollback: "Créer un commit inverse sur une branche dédiée ?",
          } as Record<string, string>
        )[action],
      )
    )
      return;
    E("");
    W(true);
    if (!action) { setSendingText(prompt); P(""); }
    try {
      const result = action
        ? await api("/jobs/" + id + "/" + action, {})
        : await api("/jobs", {
            repo,
            branch,
            model,
            prompt,
            ask,
            parent: job?.repo === repo && job.branch === branch ? id : "",
            services,
            attachment: file?.body || "",
          });
      if (action && result.id === id) H((n) => n + 1);
      else open(result.id);
    } catch (e) {
      if (!action) P(prompt);
      fail(e);
    } finally {
      setSendingText("");
      W(false);
    }
  }
  async function attach(f: File) {
    try {
      if (f.size > 3000000) throw Error("3 Mo maximum");
      const image = /^image\/(png|jpeg|webp)$/.test(f.type);
      if (
        !image &&
        (!/^[^.]+\.(md|txt|ts|js|py|css|html|json)$/i.test(f.name) ||
          f.size > 12000)
      )
        throw Error("Document texte de 12 Ko maximum");
      F({
        name: f.name,
        body: image ? (await api("/capture", f)).text : await f.text(),
      });
      show("Document joint");
    } catch (e) {
      fail(e);
    }
  }
  function dictate() {
    if (recording) {
      speech.current?.stop();
      return;
    }
    type Voice = {
      lang: string;
      start: () => void;
      stop: () => void;
      onresult: (e: { results: { transcript: string }[][] }) => void;
      onend: () => void;
      onerror: () => void;
    };
    const w = window as Window & {
      SpeechRecognition?: new () => Voice;
      webkitSpeechRecognition?: new () => Voice;
    };
    const Engine = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Engine)
      return E("Dictée indisponible ici. Utilisez le micro du clavier.");
    if (
      !sessionStorage.voice &&
      !confirm(
        "La dictée de votre navigateur peut envoyer l’audio à son fournisseur. Continuer ?",
      )
    )
      return;
    sessionStorage.voice = "yes";
    const voice = new Engine();
    voice.lang = "fr-FR";
    voice.onresult = (e) =>
      P((v) => (v + " " + e.results[0][0].transcript).trim().slice(0, 5000));
    voice.onend = () => rec(false);
    voice.onerror = () => E("Micro indisponible");
    speech.current = voice;
    voice.start();
    rec(true);
  }
  async function push() {
    try {
      if (!("PushManager" in window))
        throw Error("Push indisponible sur ce navigateur");
      const reg = await navigator.serviceWorker.ready;
      if (data?.subscribed) {
        await (await reg.pushManager.getSubscription())?.unsubscribe();
        await api("/push", {});
      } else {
        const key = data!.push.replace(/-/g, "+").replace(/_/g, "/");
        const sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: Uint8Array.from(atob(key), (c) =>
            c.charCodeAt(0),
          ),
        });
        await api("/push", sub.toJSON());
      }
      refresh();
    } catch (e) {
      fail(e);
    }
  }
  async function connect(conn: Connection, form: FormData, disconnect = false) {
    try {
      await api("/connections", {
        name: conn.name,
        repo,
        url: form.get("url") || conn.url,
        token: form.get("token") || "",
        disconnect,
      });
      refresh();
      enable([]);
      show("");
    } catch (e) {
      show("");
      fail(e);
    }
  }
  function drag(e: PointerEvent, index: number) {
    e.currentTarget.setPointerCapture(e.pointerId);
    const node = e.currentTarget as HTMLElement;
    node.onpointermove = (ev) =>
      resize((old) =>
        old.map((n, k) =>
          k === index
            ? Math.max(
                index ? 300 : 195,
                Math.min(
                  index ? innerWidth * 0.53 : innerWidth * 0.28,
                  index ? innerWidth - ev.clientX : ev.clientX,
                ),
              )
            : n,
        ),
      );
    node.onlostpointercapture = () => (node.onpointermove = null);
  }
  if (locked)
    return (
      <Connect
        status={status}
        error={statusErr}
        client={sb}
        session={auth}
        retry={check}
        enter={() => {
          setGate(false);
          H((n) => n + 1);
        }}
      />
    );
  const state = job?.state || "",
    ready = !!model && !pending && prompt.trim().length >= 3 && !active(state);
  const tools =
    cfg?.connections.filter((c) => Object.keys(c.tools).length) || [];
  return (
    <main
      style={
        {
          "--side": widths[0] + "px",
          "--right": widths[1] + "px",
        } as React.CSSProperties
      }
    >
      {side && (
        <>
          <div className="curtain" onClick={() => S(false)} />
          <aside>
            <div className="brand">
              <Mark />
              KODO
              <button aria-label="Masquer le panneau" onClick={() => S(false)}>
                <PanelLeft />
              </button>
            </div>
            <Button variant="outline" className="new" onClick={() => open()}>
              <SquarePen />
              Nouvelle conversation
              <Plus />
            </Button>
            <details className="repoSection"><summary><FolderGit2 /> Projets <small>{Object.keys(data?.projects || {}).length}</small></summary>
            {Object.keys(data?.projects || {}).length > 8 && (
              <input
                className="search"
                value={find}
                onChange={(e) => setFind(e.target.value)}
                placeholder="Filtrer les dépôts…"
                aria-label="Filtrer les dépôts"
              />
            )}
            <div className="projects">
              {Object.keys(data?.projects || {})
                .filter((k) => k.toLowerCase().includes(find.toLowerCase()))
                .sort((a, b) =>
                  a.split("/")[1].localeCompare(b.split("/")[1], "fr", {
                    sensitivity: "base",
                  }),
                )
                .map((k) => (
                  <button
                    key={k}
                    className={"item " + (repo === k ? "sel" : "")}
                    onClick={() => {
                      open();
                      select(k);
                    }}
                    title={k}
                  >
                    <FolderGit2 />
                    <span>{k.split("/")[1]}</span>
                    {repo === k && <Check />}
                  </button>
                ))}
            </div>
            {data?.github_app && (
              <a
                className="item"
                href={data.github_app}
                target="_blank"
                rel="noreferrer"
              >
                <Plus />
                <span>Ajouter un dépôt GitHub</span>
              </a>
            )}
            </details>
            <h3>Historique</h3>
            <input
              className="search"
              value={filter}
              onChange={(e) => Q(e.target.value)}
              placeholder="Rechercher…"
            />
            <div className="grow overflow-auto">
              {data?.history
                .filter((x) =>
                  x.prompt.toLowerCase().includes(filter.toLowerCase()),
                )
                .map((x) => (
                  <button
                    key={x.id}
                    className={"item " + (id === x.id ? "sel" : "")}
                    onClick={() => open(x.id)}
                  >
                    <MessageSquare />
                    <span>{x.prompt}</span>
                  </button>
                ))}
              {!data?.history.length && (
                <p className="empty">Aucune mission récente</p>
              )}
            </div>
            {data?.remaining != null && (
              <small>{data.remaining} missions restantes cette heure</small>
            )}
            <button
              className="item"
              onClick={() => {
                check();
                setGate(true);
              }}
            >
              <ShieldCheck />
              Connexion
            </button>
            <button className="item" onClick={() => show("Intégrations")}>
              <Plug />
              Intégrations
            </button>
            <button className="item" onClick={() => show("Fournisseurs IA")}>
              <Settings2 />
              Fournisseurs IA
            </button>
            {data?.push && (
              <button className="item" onClick={push}>
                <Bell />
                {data.subscribed
                  ? "Désactiver les alertes"
                  : "Activer les alertes"}
              </button>
            )}
            <button
              className="profile"
              onClick={() =>
                sb
                  ? sb.auth.signOut().then(() => setGate(true))
                  : show("Contexte du projet")
              }
            >
              <b>{auth?.user.email?.[0].toUpperCase() || "K"}</b>
              <span>
                {auth?.user.email || "Espace local"}
                <small>{sb ? "Se déconnecter" : "Contexte du projet"}</small>
              </span>
              <ChevronRight />
            </button>
            <div className="grip leftgrip" onPointerDown={(e) => drag(e, 0)} />
          </aside>
        </>
      )}
      <section className="canvas">
        <header>
          <button
            className={side ? "mobile" : ""}
            aria-label="Menu"
            onClick={() => S(!side)}
          >
            <Menu />
          </button>
          <Select
            icon={FolderGit2}
            label="Dépôt"
            options={Object.keys(data?.projects || {})}
            value={repo}
            change={(k) => {
              open();
              select(k);
            }}
          />
          {cfg && (
            <Select
              icon={GitBranch}
              label="Branche"
              options={cfg.branches}
              value={branch}
              change={(k) => {
                open();
                B(k);
              }}
            />
          )}
          <div className="grow" />
          <div className="badge">
            <i className={network && data ? "online" : ""} />
            {!network
              ? "Reconnexion…"
              : demo
                ? "Démo locale"
                : data
                  ? data.free
                    ? "Gratuit"
                    : "Connecté"
                  : "Hors ligne"}
          </div>
          <button
            aria-label="Changer le thème"
            onClick={() => {
              localStorage.theme = light ? "dark" : "light";
              theme(!light);
            }}
          >
            {light ? <Moon /> : <Sun />}
          </button>
          {job && (
            <button
              aria-label="Panneau d’exécution"
              onClick={() => {
                if (right) Z(true);
                V(!right);
              }}
            >
              <PanelRight />
            </button>
          )}
        </header>
        {err && (
          <div role="alert">
            {err}
            <button onClick={() => E("")}>
              <X />
            </button>
          </div>
        )}
        <div className="workspace">
          {center && (
            <article className={job ? "session" : ""}>
              <div className="scroll">
                {sendingText ? (
                  <div className="thread" aria-live="polite">
                    {job && <><div className="bubble">{job.prompt}</div><div className="reply">{job.answer}</div></>}
                    <div className="bubble">{sendingText}</div>
                    <div className="reply"><div className="sender"><Mark /> Kodo</div><p>Envoi en cours…</p></div>
                  </div>
                ) : !id ? (
                  <motion.section
                    className="intro"
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                  >
                    <h1>Sur quoi travaillons-nous ?</h1>
                    <p>
                      {demo
                        ? "Essayez une modification sur le dépôt local."
                        : "Une question, un bug ou une idée pour votre projet ?"}
                    </p>
                  </motion.section>
                ) : job ? (
                  <div className="thread">
                    {job.thread?.map((t, n) => (
                      <Fragment key={n}>
                        <div className="bubble">{t.prompt}</div>
                        <div className="reply">
                          <Answer value={labels[t.answer] || t.answer} />
                        </div>
                      </Fragment>
                    ))}
                    <h2 className="bubble">{job.prompt}</h2>
                    <div className="reply">
                      <div className="sender">
                        <Mark /> Kodo
                      </div>
                      <div className={"result " + state}>
                        <Answer value={state === "failed" ? "Je n’ai pas pu terminer cette demande. Réessaie dans un instant." : active(state) ? "Je travaille sur ta demande…" : (job.answer || labels[state] || state).replace(/\n\nAucun diff préparé\.$/, "")} />
                      </div>
                      <details className="activity"><summary>Détails de la mission</summary>
                      {state === "failed" && <p className="diagnostic">{job.answer || job.worker_error}</p>}
                      {job.steps.map((s) => (
                        <button
                          key={s.id}
                          className="line"
                          onClick={() => {
                            T(0);
                            V(true);
                          }}
                        >
                          <i className={s.status} />
                          {labels[s.label] || s.label}
                          <small>
                            {s.duration != null ? s.duration + " ms" : ""}
                          </small>
                        </button>
                      ))}
                      </details>
                      {!job.answer && (job.worker_error || ["failed", "interrupted"].includes(state)) && (
                        <p role="alert">{job.worker_error || job.events.at(-2)?.[1]}</p>
                      )}
                      {right && job.inspection && <p className="result">{job.inspection}</p>}
                      {job.sha && (
                        <code title={job.sha}>
                          {job.head} · {job.sha.slice(0, 8)}
                        </code>
                      )}
                      {right && job.tokens != null && (
                        <small>
                          {job.tokens} tokens{job.attempt ? " · essai " + job.attempt : ""}
                        </small>
                      )}
                      <div className="actions">
                        {job.workflow && (
                          <a href={job.workflow} target="_blank" rel="noreferrer">
                            Voir GitHub Actions ↗
                          </a>
                        )}
                        {job.worker_error && (
                          <a href="https://github.com/settings/billing" target="_blank" rel="noreferrer">
                            Quota GitHub ↗
                          </a>
                        )}
                        {job.can_inspect && !job.inspection && (
                          <Button disabled={pending} onClick={() => send("inspect")}>
                            {pending ? "Analyse…" : "Analyser sans Actions"}
                          </Button>
                        )}
                        {job.url && (
                          <>
                            <a href={job.url} target="_blank" rel="noreferrer">
                              Voir la PR ↗
                            </a>
                            <button
                              onClick={() =>
                                api("/jobs/" + id + "/deployment", {})
                                  .then((d) => D(d.status))
                                  .catch(fail)
                              }
                            >
                              Vérifier le déploiement
                            </button>
                            {deploy || job.deployment}
                          </>
                        )}
                        {actions[state]
                          ?.filter(([key]) => key !== "merge" || cfg?.merge)
                          .map(([key, title]) => (
                            <Button
                              variant={
                                ["approve", "resume", "retry"].includes(key)
                                  ? "default"
                                  : "outline"
                              }
                              disabled={pending}
                              key={key}
                              onClick={() => send(key)}
                            >
                              {title}
                            </Button>
                          ))}
                        {state === "review" && cfg?.auto && (
                          <Button onClick={() => send("approve_auto")}>
                            Approuver avec fusion auto
                          </Button>
                        )}
                      </div>
                    </div>
                    <details className="technical"><summary>Outils</summary><div className="quick">
                      {tabs.map(([name, Icon], n) => (
                        <button
                          key={name}
                          onClick={() => {
                            T(n);
                            V(true);
                          }}
                        >
                          <Icon />
                          {name}
                        </button>
                      ))}
                    </div>
                    </details>
                    <div ref={bottom} />
                  </div>
                ) : (
                  <p className="empty">Ouverture de la mission…</p>
                )}
              </div>
              <div className="dock">
                <div className="composer">
                  {file && (
                    <button onClick={() => show("Document joint")}>
                      <Paperclip />
                      {file.name}
                    </button>
                  )}
                  <textarea
                    ref={box}
                    aria-label="Mission"
                    maxLength={5000}
                    rows={1}
                    placeholder={
                      ask
                        ? "Posez une question sur le projet…"
                        : demo
                          ? "Remplace Bonjour par Bienvenue…"
                          : "Demander à Kodo"
                    }
                    value={prompt}
                    onChange={(e) => P(e.target.value)}
                    onKeyDown={(e) => {
                      if (
                        e.key === "Enter" &&
                        !e.shiftKey &&
                        !e.nativeEvent.isComposing &&
                        innerWidth >= 920 &&
                        ready
                      ) {
                        e.preventDefault();
                        send();
                      }
                    }}
                  />
                  <div className="tools">
                    <input
                      type="file"
                      ref={input}
                      hidden
                      accept=".txt,.md,.js,.ts,.json,.py,.css,.html,image/jpeg,image/png,image/webp"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) attach(f);
                        e.target.value = "";
                      }}
                    />
                    <button
                      title="Joindre un fichier"
                      aria-label="Joindre"
                      onClick={() => input.current?.click()}
                    >
                      <Plus />
                    </button>
                    <button
                      className="mode"
                      aria-label="Changer de mode"
                      onClick={() => A(!ask)}
                    >
                      {ask ? <MessageSquare /> : <Braces />}
                      {ask ? "Discussion" : "Agent"}
                    </button>
                    <span className="modelLabel">{demo ? model : "Gemini"}</span>
                    <div className="grow" />
                    <button
                      aria-label="Dicter"
                      onClick={dictate}
                      className={recording ? "recording" : ""}
                    >
                      {recording ? <AudioLines /> : <Mic />}
                    </button>
                    <button
                      className="go"
                      aria-label={active(state) ? "Arrêter la mission" : "Lancer la mission"}
                      disabled={active(state) ? pending : !ready}
                      onClick={() => send(active(state) ? "stop" : "")}
                    >
                      {active(state) ? <span className="stopGlyph" /> : <ArrowUp />}
                    </button>
                  </div>
                </div>
                {tools.map((c) => (
                  <label key={c.name} className="service">
                    <input
                      type="checkbox"
                      checked={services.includes(c.name)}
                      onChange={(e) =>
                        enable(
                          e.target.checked
                            ? [...services, c.name]
                            : services.filter((x) => x !== c.name),
                        )
                      }
                    />
                    {c.name}
                  </label>
                ))}
                {!id && demo && (
                  <div className="examples">
                    {examples.map(([Icon, name, s]) => (
                      <button
                        key={name}
                        onClick={() => {
                          P(s);
                          A(false);
                          box.current?.focus();
                        }}
                      >
                        <Icon />
                        {name}
                      </button>
                    ))}
                  </div>
                )}
                {data && !model && <p>Aucun modèle autorisé pour ce projet.</p>}
              </div>
            </article>
          )}
          {right && job && (
            <section className="inspector">
              <div className="grip" onPointerDown={(e) => drag(e, 1)} />
              <div className="paneltitle">
                <Workflow /> Exécution <div className="grow" />
                <button
                  className="desktop"
                  aria-label="Afficher ou masquer la conversation"
                  onClick={() => Z(!center)}
                >
                  <PanelTop />
                </button>
                <button
                  aria-label="Fermer le panneau"
                  onClick={() => {
                    V(false);
                    Z(true);
                  }}
                >
                  <X />
                </button>
              </div>
              <nav>
                {tabs.map(([name, Icon], n) => (
                  <button
                    className={tab === n ? "chosen" : ""}
                    key={name}
                    onClick={() => T(n)}
                  >
                    <Icon />
                    {name}
                  </button>
                ))}
              </nav>
              {tab === 0 && <Graph steps={job.steps} light={light} />}
              {tab === 1 && (
                <div className="diff">
                  {job.diff?.split("\n").map((l, n) => (
                    <pre
                      key={n}
                      className={
                        l.startsWith("+")
                          ? "plus"
                          : l.startsWith("-")
                            ? "minus"
                            : ""
                      }
                    >
                      {l}
                    </pre>
                  )) || "Aucune modification."}
                </div>
              )}
              {tab === 2 && (
                <div className="explore">
                  <input
                    placeholder="Chercher…"
                    value={query}
                    onChange={(e) => U(e.target.value)}
                  />
                  {data?.semantic && (
                    <label>
                      <input
                        type="checkbox"
                        checked={semantic}
                        onChange={(e) => sem(e.target.checked)}
                      />{" "}
                      Sémantique
                    </label>
                  )}
                  <div className="tree">
                    {files.map((path) => (
                      <button
                        key={path}
                        onClick={() =>
                          api(
                            "/jobs/" +
                              id +
                              "/files?path=" +
                              encodeURIComponent(path),
                          )
                            .then((d) => C(d.content))
                            .catch(fail)
                        }
                      >
                        {path}
                      </button>
                    ))}
                  </div>
                  {code && <Code value={code} light={light} />}
                </div>
              )}
              {tab === 3 && <Console events={job.events} />}
              {tab === 4 &&
                (job.preview ? (
                  <iframe
                    title="Aperçu"
                    sandbox=""
                    srcDoc={
                      "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; form-action 'none'\">" +
                      job.preview
                    }
                  />
                ) : (
                  <p className="empty">Aucun index.html à afficher.</p>
                ))}
            </section>
          )}
        </div>
        {!job && (
          <footer>
            <ShieldCheck />
            {demo
              ? "Git local · Aucun envoi vers GitHub"
              : "Validation avant publication"}
          </footer>
        )}
      </section>
      <Dialog.Root
        open={!!modal}
        onOpenChange={(v) => {
          if (!v) show("");
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="shade" />
          <Dialog.Content className="modal">
            <Dialog.Title>{modal}</Dialog.Title>
            <Dialog.Description>{repo}</Dialog.Description>
            {modal === "Document joint" && file && (
              <>
                <textarea
                  aria-label="Texte joint"
                  value={file.body}
                  onChange={(e) => F({ ...file, body: e.target.value })}
                />
                <small>
                  Vérifiez le texte extrait. Seuls les modèles locaux le
                  reçoivent.
                </small>
                <Button onClick={() => show("")}>Conserver</Button>
                <button
                  onClick={() => {
                    F(undefined);
                    show("");
                  }}
                >
                  Retirer
                </button>
              </>
            )}
            {modal === "Fournisseurs IA" && (
              <>
                {cfg?.models.map((m) => (
                  <button className="item" key={m} onClick={() => M(m)}>
                    <Cpu />
                    {m}
                    {model === m && <Check />}
                  </button>
                ))}
                <p>
                  {demo
                    ? "Remplacements déterministes sans appel IA."
                    : data?.free
                      ? "Modèles gratuits uniquement."
                      : "Modèles autorisés par le projet."}
                </p>
              </>
            )}
            {modal === "Contexte du projet" && (
              <pre>{JSON.stringify(cfg?.context, null, 2)}</pre>
            )}
            {modal === "Intégrations" && (
              <>
                {!cfg?.connections.length && (
                  <p>Aucun endpoint autorisé pour ce dépôt.</p>
                )}
                {cfg?.connections.map((c) => (
                  <form
                    key={c.name}
                    onSubmit={(e) => {
                      e.preventDefault();
                      connect(c, new FormData(e.currentTarget));
                    }}
                  >
                    <strong>
                      {c.name} · {c.type}
                    </strong>
                    {Object.keys(c.tools).length ? (
                      <>
                        <pre>{JSON.stringify(c.tools, null, 2)}</pre>
                        <button
                          onClick={() => connect(c, new FormData(), true)}
                          type="button"
                        >
                          Déconnecter
                        </button>
                      </>
                    ) : (
                      <>
                        <input
                          aria-label="Endpoint"
                          name="url"
                          type="url"
                          defaultValue={c.url}
                        />
                        <input
                          aria-label="Clé"
                          name="token"
                          autoComplete="off"
                          placeholder="Clé ou secret OAuth"
                          type="password"
                        />
                        <Button>Connecter</Button>
                      </>
                    )}
                  </form>
                ))}
              </>
            )}
            <Dialog.Close aria-label="Fermer" className="close">
              <X />
            </Dialog.Close>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </main>
  );
}
