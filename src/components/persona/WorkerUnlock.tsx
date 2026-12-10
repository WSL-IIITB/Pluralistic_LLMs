/**
 * On the static site the persona tools run through the chat Worker, which needs the team passphrase (the same one
 * the Ask chat uses, kept for this browser session). Renders nothing once it is entered, or with a backend.
 */

import { Lock } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PERSONA_VIA_WORKER } from "@/lib/worldview";
import { useChatStore } from "@/lib/worldview/chatStore";

export function WorkerUnlock() {
  const passphrase = useChatStore((s) => s.passphrase);
  const setPassphrase = useChatStore((s) => s.setPassphrase);
  const [value, setValue] = useState("");
  if (!PERSONA_VIA_WORKER || passphrase) return null;
  return (
    <form
      className="flex flex-wrap items-center gap-2 rounded-lg border border-panel-border bg-background/50 px-3 py-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) setPassphrase(value);
      }}
    >
      <Lock className="size-3.5 text-muted-foreground" aria-hidden />
      <span className="text-[11.5px] text-muted-foreground">
        The persona tools use the team passphrase (the same one as the Ask chat).
      </span>
      <Input
        type="password"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Team passphrase"
        aria-label="Team passphrase"
        className="h-7 w-44 text-[12px]"
      />
      <Button type="submit" size="sm" className="h-7 text-[12px]" disabled={!value.trim()}>
        Unlock
      </Button>
    </form>
  );
}
