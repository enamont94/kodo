"use client";
import { useEffect, useRef } from "react";
import { editor } from "monaco-editor/editor/editor.api.js";
export default function Code({
  value,
  light,
}: {
  value: string;
  light: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const instance = editor.create(host.current!, {
      value,
      readOnly: true,
      automaticLayout: true,
      theme: light ? "vs" : "vs-dark",
      minimap: { enabled: false },
      fontSize: 13,
      wordWrap: "on",
      scrollBeyondLastLine: false,
      links: false,
    });
    return () => instance.dispose();
  }, [value, light]);
  return <div className="editor" ref={host} />;
}
