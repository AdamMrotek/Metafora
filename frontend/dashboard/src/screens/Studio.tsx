import { useCallback, useEffect, useState } from 'react';
import type { StudioProtocol } from '@metafora/contracts';
import { get, post } from '../api.ts';
import { relative } from '../format.ts';
import { Link, navigate } from '../router.tsx';

/**
 * Every published version, and where it stands.
 *
 * A version is immutable, so the only things an author can do to one are the two
 * that do not change it: take it off the list new calls are queued from, and
 * put it back. Withdrawing affects new dispatch only -- a call already queued
 * against it still starts, and a filed one still reads -- which is what the
 * sentence under the title says, because it is the thing an author most needs
 * to know before pressing the button.
 *
 * `canChange` is the server's decision about this caller and this row. The
 * button is drawn from it and not from who wrote the version, so the rule lives
 * in `shared/auth/policy.py` and nowhere in this file.
 */
export function Studio() {
  const [rows, setRows] = useState<StudioProtocol[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    get<StudioProtocol[]>('/studio/protocols')
      .then(setRows)
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function toggle(row: StudioProtocol) {
    setBusy(row.id);
    setError(null);
    try {
      await post(`/studio/protocols/${row.id}/${row.offered ? 'withdraw' : 'offer'}`);
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="page">
      <div className="greet">
        <b>Studio</b>
        <span>
          {rows ? `${rows.filter((r) => r.offered).length} of ${rows.length} versions offered` : ''}
          {' · '}withdrawing a version stops new calls being queued against it — calls already
          queued still start, and filed ones still read
        </span>
      </div>

      <div className="panel">
        <div className="toolbar">
          <span className="toolbar__t">Published versions</span>
          <span className="grow" />
          <button className="btn-grad" type="button" onClick={() => navigate('/studio/new')}>
            New protocol
          </button>
        </div>

        {error && <p className="note note--bad">{error}</p>}

        <table className="dt">
          <thead>
            <tr>
              <th style={{ width: '34%' }}>Protocol</th>
              <th>Status</th>
              <th>Author</th>
              <th>Calls</th>
              <th>Published</th>
              <th style={{ width: '24%' }} />
            </tr>
          </thead>
          <tbody>
            {(rows ?? []).map((row) => (
              <tr key={row.id}>
                <td>
                  <span className="who">{row.label}</span>
                  <span className="sub mono">{row.id}</span>
                </td>
                <td>
                  <span className={`pill ${row.offered ? 'pill--accent' : 'pill--faint'}`}>
                    <span className="pill__d" />
                    {row.offered ? 'Offered' : 'Withdrawn'}
                  </span>
                </td>
                <td>{row.authoredBy ?? 'seeded from code'}</td>
                <td className="mono">{row.interviews}</td>
                <td>{relative(row.createdAt)}</td>
                <td className="studio-actions">
                  <Link className="act-link" to={`/studio/new?from=${encodeURIComponent(row.id)}`}>
                    New version from this
                  </Link>
                  {row.canChange && (
                    <button
                      className="studio-btn"
                      type="button"
                      disabled={busy === row.id}
                      onClick={() => toggle(row)}
                    >
                      {row.offered ? 'Withdraw' : 'Offer again'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {rows && rows.length === 0 && (
              <tr>
                <td colSpan={6}>Nothing is published yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
