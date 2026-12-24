"use client";
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

export function useMedia(query: string) {
  return useSyncExternalStore(
    useCallback(
      (notify) => {
        const m = matchMedia(query);
        m.addEventListener("change", notify);
        return () => m.removeEventListener("change", notify);
      },
      [query],
    ),
    () => matchMedia(query).matches,
    () => false,
  );
}
export const useDesktop = () => useMedia("(min-width: 920px)");

export function useOnline() {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener("online", notify);
      window.addEventListener("offline", notify);
      return () => {
        window.removeEventListener("online", notify);
        window.removeEventListener("offline", notify);
      };
    },
    () => navigator.onLine,
    () => true,
  );
}

/** Track the visible area so the composer and sheets stay above the iOS keyboard. */
export function useViewport() {
  useEffect(() => {
    const view = window.visualViewport;
    const root = document.documentElement;
    const update = () => {
      // Pinch-zoom also shrinks the visual viewport: only react to the keyboard.
      if (view && view.scale > 1.05) return;
      const height = view?.height || innerHeight;
      const top = view?.offsetTop || 0;
      const keyboard = Math.max(0, innerHeight - height - top);
      root.style.setProperty("--vh", height + "px");
      root.style.setProperty("--top", top + "px");
      root.style.setProperty("--keyboard", keyboard + "px");
      root.toggleAttribute("data-keyboard", keyboard > 120);
    };
    update();
    view?.addEventListener("resize", update);
    view?.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      view?.removeEventListener("resize", update);
      view?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);
}

export type Theme = "system" | "light" | "dark";
export function useTheme() {
  const [theme, set] = useState<Theme>("system");
  const systemLight = useMedia("(prefers-color-scheme: light)");
  const light = theme === "system" ? systemLight : theme === "light";
  useEffect(() => {
    const saved = localStorage.theme;
    if (saved === "light" || saved === "dark") set(saved);
  }, []);
  useEffect(() => {
    // Until the saved preference is read, keep what the inline script applied.
    if (theme === "system" && localStorage.theme) return;
    document.documentElement.dataset.theme = light ? "light" : "dark";
    document
      .querySelectorAll('meta[name="theme-color"]')
      .forEach((m) => m.setAttribute("content", light ? "#ffffff" : "#141413"));
  }, [theme, light]);
  return {
    theme,
    light,
    setTheme(next: Theme) {
      if (next === "system") localStorage.removeItem("theme");
      else localStorage.theme = next;
      set(next);
    },
  };
}
/** Current time, ticking every second while something is running. */
export function useNow(ticking: boolean) {
  const [now, set] = useState(() => Date.now());
  useEffect(() => {
    if (!ticking) return;
    set(Date.now());
    const timer = setInterval(() => set(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [ticking]);
  return now;
}
