import { useCallback, useEffect, useMemo, useState } from "react";
import { deleteJson, getJson, postJson } from "./api";
import { usePolling } from "./usePolling";

export type Quote = { id: number; author: string; quote: string; category: string };
type QuoteList = { quotes: Quote[]; categories: string[] };
type Moment = { show: boolean; reason: string | null; quote: Quote | null };

const SEEN_KEY = "quotes.shown-on";

function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
}

function seenToday(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === today();
  } catch {
    return false;
  }
}

function markSeen() {
  try {
    window.localStorage.setItem(SEEN_KEY, today());
  } catch {
    /* private window: it may show again on reload */
  }
}

/** A quote on a hard day (S&P down more than 1%, or the VIX up 15%+), once a day. */
export function QuoteMoment() {
  const [m, setM] = useState<Moment | null>(null);
  const [closed, setClosed] = useState(seenToday());
  const load = useCallback(async (current: () => boolean) => {
    if (seenToday()) return;
    try {
      const r = await getJson<Moment>("/api/quotes/moment");
      if (current()) setM(r);
    } catch {
      /* the next poll retries */
    }
  }, []);
  usePolling(load, 60000);
  useEffect(() => {
    if (m?.show) markSeen();
  }, [m?.show]);
  if (closed || !m?.show || !m.quote) return null;
  return (
    <aside className="quote-moment" role="status" aria-label="A trading quote">
      <div className="quote-why">{m.reason}</div>
      <blockquote>“{m.quote.quote}”</blockquote>
      <div className="quote-by">
        {m.quote.author} · <span className="dim-text">{m.quote.category}</span>
      </div>
      <div className="quote-actions">
        <a href="#/settings/quotes" onClick={() => setClosed(true)}>
          More quotes
        </a>
        <button type="button" className="small" onClick={() => setClosed(true)}>
          Close
        </button>
      </div>
    </aside>
  );
}

/** Settings, Quotes: read them by category, add your own, remove any. */
export function QuotesTab() {
  const [list, setList] = useState<QuoteList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cat, setCat] = useState<string>("");
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState({ author: "", quote: "", category: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getJson<QuoteList>("/api/quotes").then(setList, (e) => setError(String(e.message)));
  }, []);
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (list?.quotes ?? []).filter(
      (x) => (!cat || x.category === cat) && (!q || `${x.quote} ${x.author}`.toLowerCase().includes(q)),
    );
  }, [list, cat, search]);
  const run = async (p: Promise<QuoteList>) => {
    setBusy(true);
    setError(null);
    try {
      setList(await p);
      return true;
    } catch (e) {
      setError(String((e as Error).message));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run(postJson<QuoteList>("/api/quotes", draft))) setDraft({ author: draft.author, quote: "", category: draft.category });
  };
  const remove = (q: Quote) => {
    if (window.confirm(`Remove this quote by ${q.author}?\n\n“${q.quote}”`)) run(deleteJson<QuoteList>(`/api/quotes/${q.id}`));
  };
  if (!list) return error ? <div className="banner warn">{error}</div> : <div className="empty">Loading…</div>;
  return (
    <section className="quotes-tab">
      <h2>Quotes</h2>
      <p className="dim small">
        One shows on a hard day: the S&amp;P down more than 1%, or the VIX up 15% or more. At most once a day, from
        Volatility and Market Perspective first.
      </p>
      <div className="quote-filters">
        <div className="seg" role="group" aria-label="Category">
          <button type="button" aria-pressed={!cat} onClick={() => setCat("")}>
            All {list.quotes.length}
          </button>
          {list.categories.map((c) => (
            <button key={c} type="button" aria-pressed={cat === c} onClick={() => setCat(c)}>
              {c} {list.quotes.filter((x) => x.category === c).length}
            </button>
          ))}
        </div>
        <input type="search" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search quotes" />
      </div>
      {error ? <div className="banner warn">{error}</div> : null}
      <ul className="quote-list">
        {shown.map((q) => (
          <li key={q.id}>
            <blockquote>“{q.quote}”</blockquote>
            <div className="quote-by">
              {q.author} · <span className="dim-text">{q.category}</span>
              <button type="button" className="link danger-text" disabled={busy} onClick={() => remove(q)}>
                Remove
              </button>
            </div>
          </li>
        ))}
        {shown.length ? null : <li className="dim-text">No quotes here.</li>}
      </ul>
      <form className="quote-add" onSubmit={add}>
        <h3>Add a quote</h3>
        <textarea
          required
          rows={3}
          maxLength={600}
          placeholder="The quote"
          value={draft.quote}
          onChange={(e) => setDraft({ ...draft, quote: e.target.value })}
        />
        <div className="quote-add-row">
          <input required maxLength={80} placeholder="Author" value={draft.author} onChange={(e) => setDraft({ ...draft, author: e.target.value })} />
          <input
            required
            maxLength={40}
            list="quote-cats"
            placeholder="Category (pick or type a new one)"
            value={draft.category}
            onChange={(e) => setDraft({ ...draft, category: e.target.value })}
          />
          <datalist id="quote-cats">
            {list.categories.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
          <button type="submit" className="primary" disabled={busy}>
            Add
          </button>
        </div>
      </form>
    </section>
  );
}
