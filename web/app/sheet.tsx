"use client";
import { useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "./button";

/** Bottom sheet on a phone, centred dialog on a computer. */
export function Sheet({
  open = true,
  close,
  title,
  description,
  size = "",
  children,
}: {
  open?: boolean;
  close: () => void;
  title: string;
  description?: React.ReactNode;
  size?: "" | "tall" | "wide";
  children?: React.ReactNode;
}) {
  // There is no Radix trigger: give the focus back to what opened the sheet.
  const [opener] = useState(() =>
    typeof document === "undefined"
      ? null
      : (document.activeElement as HTMLElement | null),
  );
  return (
    <Dialog.Root open={open} onOpenChange={(v) => !v && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="shade" />
        <Dialog.Content
          className={"sheet " + size}
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            if (opener?.isConnected) opener.focus();
          }}
          {...(description ? {} : { "aria-describedby": undefined })}
        >
          <div className="sheetHead">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close aria-label="Fermer" className="iconBtn">
              <X />
            </Dialog.Close>
          </div>
          <div className="sheetBody">
            {description && (
              <Dialog.Description className="sheetLead">
                {description}
              </Dialog.Description>
            )}
            {children}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export type Question = {
  title: string;
  body: string;
  action: string;
  warning?: string;
  danger?: boolean;
};
/** Accessible replacement for window.confirm: `await confirm({...})`. */
export function useConfirm() {
  const [question, ask] = useState<Question>();
  const answer = useRef<(ok: boolean) => void>(undefined);
  function settle(ok: boolean) {
    ask(undefined);
    answer.current?.(ok);
    answer.current = undefined;
  }
  return {
    confirm: (q: Question) =>
      new Promise<boolean>((resolve) => {
        answer.current?.(false);
        answer.current = resolve;
        ask(q);
      }),
    element: question && (
      <Sheet
        close={() => settle(false)}
        title={question.title}
        description={question.body}
      >
        {question.warning && <p className="notice warn">{question.warning}</p>}
        <div className="sheetActions">
          <Button variant="outline" onClick={() => settle(false)}>
            Annuler
          </Button>
          <Button
            variant={question.danger ? "danger" : "primary"}
            onClick={() => settle(true)}
          >
            {question.action}
          </Button>
        </div>
      </Sheet>
    ),
  };
}
