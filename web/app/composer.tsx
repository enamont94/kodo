"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowUp,
  AudioLines,
  Braces,
  LoaderCircle,
  MessageSquare,
  Mic,
  Paperclip,
  Plug,
  Plus,
  X,
} from "lucide-react";
import type { Api } from "./api";
import { Button, IconButton } from "./button";
import { Sheet, type Question } from "./sheet";
import type { Connection } from "./types";

export type Attachment = { name: string; body: string };
type Voice = {
  lang: string;
  start: () => void;
  stop: () => void;
  onresult: (e: { results: { transcript: string }[][] }) => void;
  onend: () => void;
  onerror: () => void;
};
const MAX = 12000;

export function Composer({
  api,
  prompt,
  setPrompt,
  ask,
  setAsk,
  file,
  setFile,
  services,
  setServices,
  connections,
  demo,
  running,
  stoppable,
  steerable,
  continues,
  pending,
  ready,
  send,
  stop,
  confirm,
  fail,
  box,
}: {
  api: Api;
  prompt: string;
  setPrompt: React.Dispatch<React.SetStateAction<string>>;
  ask: boolean;
  setAsk: (v: boolean) => void;
  file?: Attachment;
  setFile: (f?: Attachment) => void;
  services: string[];
  setServices: (s: string[]) => void;
  connections: Connection[];
  demo?: boolean;
  running: boolean;
  /** False while publishing or merging: the server no longer accepts a stop. */
  stoppable: boolean;
  /** The user can write to the agent while it works. */
  steerable: boolean;
  /** Placeholder when the next message extends an existing draft or PR. */
  continues: string;
  pending: boolean;
  ready: boolean;
  send: () => void;
  stop: () => void;
  confirm: (q: Question) => Promise<boolean>;
  fail: (e: unknown) => void;
  box: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const input = useRef<HTMLInputElement>(null);
  const speech = useRef<Voice>(undefined);
  const [recording, setRecording] = useState(false);
  const [reading, setReading] = useState(false);
  const [review, setReview] = useState(false);
  const stops = running && !(steerable && prompt.trim());
  const tools = connections.filter((c) => Object.keys(c.tools || {}).length);

  useLayoutEffect(() => {
    const node = box.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = node.scrollHeight + "px";
  }, [prompt, box]);
  useEffect(() => () => speech.current?.stop(), []);

  async function attach(f: File) {
    setReading(true);
    try {
      if (f.size > 3000000) throw Error("Pièce jointe limitée à 3 Mo.");
      const image = /^image\/(png|jpeg|webp)$/.test(f.type);
      if (
        !image &&
        (!/^[^.]+\.(md|txt|ts|js|py|css|html|json)$/i.test(f.name) ||
          f.size > MAX)
      )
        throw Error("Joignez une image ou un document texte de 12 Ko maximum.");
      const body: string = image
        ? (await api.post("/capture", f)).text
        : await f.text();
      setFile({ name: f.name, body: body.slice(0, MAX) });
      setReview(true);
    } catch (e) {
      fail(e);
    } finally {
      setReading(false);
    }
  }
  async function dictate() {
    if (recording) return speech.current?.stop();
    const w = window as Window & {
      SpeechRecognition?: new () => Voice;
      webkitSpeechRecognition?: new () => Voice;
    };
    const Engine = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Engine)
      return fail(
        Error("Dictée indisponible ici. Utilisez le micro du clavier."),
      );
    if (!sessionStorage.voice) {
      const ok = await confirm({
        title: "Dicter la demande ?",
        body: "La dictée du navigateur peut envoyer l’audio à son fournisseur (Apple, Google…). Kodo ne reçoit que le texte.",
        action: "Dicter",
      });
      if (!ok) return;
      sessionStorage.voice = "yes";
    }
    const voice = new Engine();
    voice.lang = "fr-FR";
    voice.onresult = (e) =>
      setPrompt((v) =>
        (v + " " + e.results[0][0].transcript).trim().slice(0, 5000),
      );
    voice.onend = () => setRecording(false);
    voice.onerror = () => {
      setRecording(false);
      fail(Error("Micro indisponible."));
    };
    speech.current = voice;
    try {
      voice.start();
      setRecording(true);
    } catch {
      fail(Error("Micro indisponible."));
    }
  }
  return (
    <div className="composer">
      {(file || reading) && (
        <div className="attached">
          <button
            type="button"
            className="fileChip"
            disabled={reading}
            onClick={() => setReview(true)}
          >
            {reading ? <LoaderCircle className="spin" /> : <Paperclip />}
            <span>{reading ? "Lecture du fichier…" : file!.name}</span>
          </button>
          {file && (
            <IconButton
              label={"Retirer " + file.name}
              onClick={() => setFile(undefined)}
            >
              <X />
            </IconButton>
          )}
        </div>
      )}
      <textarea
        ref={box}
        aria-label="Mission"
        maxLength={5000}
        rows={1}
        enterKeyHint="enter"
        placeholder={
          steerable
            ? "Ajoutez une précision"
            : running
              ? "Kodo travaille…"
              : ask
                ? "Posez une question sur le projet"
                : continues
                  ? continues
                  : demo
                    ? "Remplace Bonjour par Bienvenue"
                    : "Décrivez ce qu’il faut changer"
        }
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        onKeyDown={(e) => {
          if (
            e.key === "Enter" &&
            !e.shiftKey &&
            !e.nativeEvent.isComposing &&
            matchMedia("(min-width: 920px) and (pointer: fine)").matches
          ) {
            e.preventDefault();
            if (ready) send();
          }
        }}
      />
      <div className="tools">
        <input
          type="file"
          ref={input}
          hidden
          aria-label="Fichier à joindre"
          accept=".txt,.md,.js,.ts,.json,.py,.css,.html,image/jpeg,image/png,image/webp"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) attach(f);
            e.target.value = "";
          }}
        />
        <IconButton
          label="Joindre un fichier"
          onClick={() => input.current?.click()}
        >
          <Plus />
        </IconButton>
        <button
          type="button"
          className="mode"
          aria-label={
            "Mode " + (ask ? "Discussion" : "Agent") + ". Changer de mode"
          }
          title={
            ask
              ? "Discussion : Kodo répond sans modifier le code"
              : "Agent : Kodo prépare des modifications"
          }
          onClick={() => setAsk(!ask)}
        >
          {ask ? <MessageSquare /> : <Braces />}
          {ask ? "Discussion" : "Agent"}
        </button>
        {tools.map((c) => (
          <button
            type="button"
            key={c.name}
            className="mode service"
            aria-pressed={services.includes(c.name)}
            onClick={() =>
              setServices(
                services.includes(c.name)
                  ? services.filter((x) => x !== c.name)
                  : [...services, c.name],
              )
            }
          >
            <Plug />
            <span>{c.name}</span>
          </button>
        ))}
        <span className="grow" />
        <IconButton
          label={recording ? "Arrêter la dictée" : "Dicter"}
          onClick={dictate}
          className={recording ? "recording" : ""}
        >
          {recording ? <AudioLines /> : <Mic />}
        </IconButton>
        <button
          type="button"
          className={"go" + (stops ? " stop" : "")}
          aria-label={
            stops
              ? "Arrêter la mission"
              : running
                ? "Envoyer à Kodo"
                : "Lancer la mission"
          }
          disabled={stops ? pending || !stoppable : !ready}
          onClick={stops ? stop : send}
        >
          {pending ? (
            <LoaderCircle className="spin" />
          ) : stops ? (
            <span className="stopGlyph" />
          ) : (
            <ArrowUp />
          )}
        </button>
      </div>
      {review && file && (
        <Sheet
          close={() => setReview(false)}
          title="Document joint"
          description={
            demo
              ? "Vérifiez le texte extrait."
              : "Vérifiez le texte extrait : il est envoyé à Google Gemini avec votre demande."
          }
        >
          <textarea
            className="field"
            aria-label="Texte joint"
            rows={9}
            maxLength={MAX}
            value={file.body}
            onChange={(e) => setFile({ ...file, body: e.target.value })}
          />
          <div className="sheetActions">
            <Button
              variant="outline"
              onClick={() => {
                setFile(undefined);
                setReview(false);
              }}
            >
              Retirer
            </Button>
            <Button onClick={() => setReview(false)}>Conserver</Button>
          </div>
        </Sheet>
      )}
    </div>
  );
}
