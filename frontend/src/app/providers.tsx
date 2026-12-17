"use client";

import React, { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ActorProvider } from "@/lib/actor";
import { WalkthroughProvider } from "@/components/layout/guided-walkthrough";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            retry: 1,
          },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <ActorProvider>
        <WalkthroughProvider>{children}</WalkthroughProvider>
      </ActorProvider>
    </QueryClientProvider>
  );
}
