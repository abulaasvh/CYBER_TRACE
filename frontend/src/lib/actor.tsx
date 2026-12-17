"use client";

import React, { createContext, useContext, useState } from "react";

export type ActorRole = "analyst" | "supervisor" | "admin";

interface ActorContextValue {
  actorName: string;
  actorRole: ActorRole;
  setActorName: (name: string) => void;
  setActorRole: (role: ActorRole) => void;
}

const ActorContext = createContext<ActorContextValue | null>(null);

export function ActorProvider({ children }: { children: React.ReactNode }) {
  const [actorName, setActorName] = useState("Inspector Demo");
  const [actorRole, setActorRole] = useState<ActorRole>("analyst");

  return (
    <ActorContext.Provider
      value={{ actorName, actorRole, setActorName, setActorRole }}
    >
      {children}
    </ActorContext.Provider>
  );
}

export function useActor(): ActorContextValue {
  const ctx = useContext(ActorContext);
  if (!ctx) {
    throw new Error("useActor must be used inside ActorProvider");
  }
  return ctx;
}
