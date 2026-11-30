// `/`: the role's home page, or /signin.

import { Navigate } from "react-router-dom";
import { homeFor } from "../auth/session";
import { useMe } from "../auth/useMe";
import { ErrorState, Loading } from "../components/PageState";

export function RootRedirect() {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (me.data === undefined) return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  return <Navigate to={me.data ? homeFor(me.data.role) : "/signin"} replace />;
}
