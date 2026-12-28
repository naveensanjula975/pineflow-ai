import { ApiError } from "@pineflow/api-client";
import type { UseQueryResult } from "@tanstack/react-query";
import { CircleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/surface";

export function PageHeader({ title, description, children }: { title: string; description?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-muted">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <Icon className="mb-3 size-8 text-muted" aria-hidden />
      <p className="font-medium">{title}</p>
      <p className="mt-1 max-w-md text-muted">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  const reference = error instanceof ApiError ? error.correlationId : null;
  return (
    <div role="alert" className="flex flex-col items-center px-6 py-12 text-center">
      <CircleAlert className="mb-3 size-8 text-negative-text" aria-hidden />
      <p className="font-medium">This couldn&apos;t be loaded</p>
      <p className="mt-1 max-w-md text-muted">{error.message}</p>
      {reference && <p className="mt-1 font-mono text-xs text-muted">Reference {reference}</p>}
      {retry && <Button className="mt-4" onClick={retry}>Try again</Button>}
    </div>
  );
}

/** One place for the loading, error and loaded states of a query. */
export function QueryView<T>({ query, children, skeleton }: { query: UseQueryResult<T, Error>; children: (data: T) => ReactNode; skeleton?: ReactNode }) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  return <div role="status" aria-label="Loading">{skeleton ?? <Skeleton className="h-48 w-full" />}</div>;
}
