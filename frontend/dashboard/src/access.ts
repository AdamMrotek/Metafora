import type { Account } from '@metafora/contracts';
import type { Route } from './router.tsx';

/**
 * What a screen needs, and where an account lands.
 *
 * Nothing here decides anything. `account.actions` is the server's policy
 * (`shared/auth/policy.py`) read for this caller by `GET /me`, so a screen is
 * drawn when the server would answer its requests and not when a role's name
 * happens to match. A hand-edited client gets nowhere it was not going to: the
 * server still refuses.
 */

export const NEEDS: Record<Route['name'], string> = {
  dashboard: 'record.read',
  interview: 'record.read',
  patients: 'record.read',
  deployments: 'record.read',
  studio: 'studio.read',
  'studio-edit': 'studio.publish',
  // Answered by a redirect, never drawn; `account.read` is what everyone holds.
  notfound: 'account.read',
};

export const can = (account: Account, action: string): boolean =>
  account.actions.includes(action);

/** Where this account starts, and where a bounced address is sent. */
export function homeFor(account: Account): string {
  if (can(account, 'record.read')) return '/';
  if (can(account, 'studio.read')) return '/studio';
  return '/';
}

export const mayOpen = (account: Account, route: Route): boolean =>
  can(account, NEEDS[route.name]);
