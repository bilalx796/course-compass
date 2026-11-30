// Remounts everything below it when a session ends, so no local UI state of the previous user
// survives (docs/spec.md → Frontend structure → Session isolation, "reset the protected route
// subtree"). It sits at the root route, so the sign-in page is reset too.

import { Fragment, useSyncExternalStore, type ReactNode } from "react";
import { currentGeneration, subscribeGeneration } from "./session";

export function SessionBoundary({ children }: { children: ReactNode }) {
  const generation = useSyncExternalStore(subscribeGeneration, currentGeneration);
  return <Fragment key={generation}>{children}</Fragment>;
}
