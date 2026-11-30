import { useEffect, useState } from 'react';
export type Resource<T> = { state: 'loading' } | { state: 'error'; message: string } | { state: 'ready'; data: T };
export function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [resource, setResource] = useState<Resource<T>>({ state: 'loading' });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setResource({ state: 'loading' });
    load(controller.signal).then(data => { if (!controller.signal.aborted) setResource({ state: 'ready', data }); }, () => {
      if (!controller.signal.aborted) setResource({ state: 'error', message: 'The demo data could not be loaded. Please retry.' });
    });
    return () => controller.abort();
  }, [load, revision]);
  return { resource, retry: () => setRevision(n => n + 1) };
}
