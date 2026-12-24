"use client";
import { useState } from "react";
import { Connect } from "./connect";
import { Mark } from "./mark";
import { Studio } from "./studio";
import { useSession } from "./use-session";
import { useTheme, useViewport } from "./use-screen";

export default function App() {
  useViewport();
  const { theme, light, setTheme } = useTheme();
  const { status, error, client, session, api, check, loading, unlocked } =
    useSession();
  const [gate, setGate] = useState(false);
  if (loading)
    return (
      <main className="splash" role="status">
        <Mark size={56} live />
        <span className="sr">Connexion au serveur Kodo…</span>
      </main>
    );
  if (gate || !unlocked)
    return (
      <Connect
        status={status}
        error={error}
        client={client}
        session={session}
        retry={check}
        enter={() => setGate(false)}
      />
    );
  return (
    <Studio
      key={session?.user.id || "local"}
      {...{ api, client, session, theme, light, setTheme }}
      showStatus={() => {
        check();
        setGate(true);
      }}
    />
  );
}
