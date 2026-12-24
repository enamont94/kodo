"use client";
import { useEffect, useRef } from "react";
import { editor } from "monaco-editor/editor/editor.api.js";
import "monaco-editor/languages/definitions/css/register.js";
import "monaco-editor/languages/definitions/dockerfile/register.js";
import "monaco-editor/languages/definitions/go/register.js";
import "monaco-editor/languages/definitions/html/register.js";
import "monaco-editor/languages/definitions/java/register.js";
import "monaco-editor/languages/definitions/javascript/register.js";
import "monaco-editor/languages/definitions/markdown/register.js";
import "monaco-editor/languages/definitions/php/register.js";
import "monaco-editor/languages/definitions/python/register.js";
import "monaco-editor/languages/definitions/ruby/register.js";
import "monaco-editor/languages/definitions/rust/register.js";
import "monaco-editor/languages/definitions/scss/register.js";
import "monaco-editor/languages/definitions/shell/register.js";
import "monaco-editor/languages/definitions/sql/register.js";
import "monaco-editor/languages/definitions/typescript/register.js";
import "monaco-editor/languages/definitions/xml/register.js";
import "monaco-editor/languages/definitions/yaml/register.js";

const languages: Record<string, string> = {
  js: "javascript",
  jsx: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  json: "javascript",
  ts: "typescript",
  tsx: "typescript",
  py: "python",
  css: "css",
  scss: "scss",
  html: "html",
  svg: "xml",
  xml: "xml",
  md: "markdown",
  yml: "yaml",
  yaml: "yaml",
  sh: "shell",
  sql: "sql",
  go: "go",
  rs: "rust",
  rb: "ruby",
  php: "php",
  java: "java",
  dockerfile: "dockerfile",
};
(
  self as unknown as { MonacoEnvironment: { getWorker: () => Worker } }
).MonacoEnvironment = {
  getWorker: () =>
    new Worker(
      new URL("monaco-editor/editor/editor.worker.js", import.meta.url),
    ),
};
export default function Code({
  value,
  path,
  light,
}: {
  value: string;
  path: string;
  light: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const instance = editor.create(host.current!, {
      value,
      language:
        languages[path.split(/[./]/).pop()!.toLowerCase()] || "plaintext",
      readOnly: true,
      domReadOnly: true,
      automaticLayout: true,
      theme: light ? "vs" : "vs-dark",
      minimap: { enabled: false },
      fontSize: 13,
      wordWrap: "off",
      scrollBeyondLastLine: false,
      links: false,
      padding: { top: 10 },
      ariaLabel: "Contenu de " + path,
    });
    return () => {
      instance.getModel()?.dispose();
      instance.dispose();
    };
  }, [value, path, light]);
  return <div className="editor" ref={host} />;
}
