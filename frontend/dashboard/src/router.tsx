import { useCallback, useEffect, useState, type ReactNode } from 'react';

/**
 * Four screens and no router dependency.
 *
 * The whole of it: read `location.pathname`, push to it, and re-render on
 * `popstate`. Deep links work because `vercel.json` sends every unmatched path
 * to `index.html`, which is the one piece of hosting this file depends on.
 */

export type Route =
  | { name: 'dashboard' }
  | { name: 'interview'; id: string }
  | { name: 'patients' }
  | { name: 'deployments' }
  | { name: 'studio' }
  /** `from` is a published version to start the draft from. */
  | { name: 'studio-edit'; from?: string }
  /** A path no screen answers. `App` redirects it home rather than drawing the
   *  dashboard at a URL that is not the dashboard's. */
  | { name: 'notfound' };

export function parse(pathname: string, search = ''): Route {
  const match = /^\/interviews\/(.+)$/.exec(pathname);
  if (match?.[1]) return { name: 'interview', id: decodeURIComponent(match[1]) };
  if (pathname === '/') return { name: 'dashboard' };
  if (pathname === '/patients') return { name: 'patients' };
  if (pathname === '/deployments') return { name: 'deployments' };
  if (pathname === '/studio') return { name: 'studio' };
  if (pathname === '/studio/new') {
    const from = new URLSearchParams(search).get('from');
    return from ? { name: 'studio-edit', from } : { name: 'studio-edit' };
  }
  return { name: 'notfound' };
}

/** `replace` is for redirects: the address that was bounced must not stay in
 *  the history, or Back lands on it and bounces again. */
export function navigate(to: string, options: { replace?: boolean } = {}): void {
  if (to === window.location.pathname + window.location.search) return;
  if (options.replace) window.history.replaceState({}, '', to);
  else window.history.pushState({}, '', to);
  window.dispatchEvent(new PopStateEvent('popstate'));
}

const current = () => parse(window.location.pathname, window.location.search);

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(current);

  useEffect(() => {
    const onPop = () => setRoute(current());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  return route;
}

/** An anchor that navigates without a reload — and is still a real `href`, so
 *  middle-click, copy-link and the status bar all behave. */
export function Link({
  to,
  children,
  ...rest
}: { to: string; children: ReactNode } & React.AnchorHTMLAttributes<HTMLAnchorElement>) {
  const onClick = useCallback(
    (event: React.MouseEvent<HTMLAnchorElement>) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
      event.preventDefault();
      navigate(to);
    },
    [to],
  );
  return (
    <a href={to} onClick={onClick} {...rest}>
      {children}
    </a>
  );
}
