import { useEffect, useMemo, useState } from 'react';
import Head from 'next/head';
import Link from 'next/link';
import library from '../data/solutionLibrary.json';

type Entry = (typeof library.entries)[number];

const VERDICT_STYLE: Record<string, { label: string; colour: string; bg: string; border: string }> = {
  QUANTUM_ADVANTAGE: { label: 'Quantum advantage', colour: '#1d4ed8', bg: '#eff6ff', border: '#bfdbfe' },
  HPC_PREFERRED: { label: 'HPC preferred', colour: '#a16207', bg: '#fefce8', border: '#fde68a' },
  AI_ML_PREFERRED: { label: 'AI/ML preferred', colour: '#6d28d9', bg: '#f5f3ff', border: '#ddd6fe' },
  INCONCLUSIVE: { label: 'Inconclusive', colour: '#475569', bg: '#f8fafc', border: '#cbd5e1' },
};

const FILTER_NAMES: Record<string, string> = {
  F1_proven_speedup: 'F1 Proven speedup',
  F2_io_survives: 'F2 Survives data I/O',
  F3_qec_survives: 'F3 Survives error correction',
  F4_naturally_quantum: 'F4 Naturally quantum',
  F5_crossover_feasible: 'F5 Crossover feasible',
  F6_state_preparation: 'F6 State preparation',
};

const CHECK_LABEL: Record<string, string> = {
  resolved: 'link checked',
  missing: 'link not found',
  no_target: 'not checkable',
  unchecked: 'not checked',
};

function verdictStyle(verdict: string) {
  return VERDICT_STYLE[verdict] ?? { label: verdict.replace(/_/g, ' '), colour: '#334155', bg: '#f8fafc', border: '#e2e8f0' };
}

function matches(entry: Entry, query: string): boolean {
  if (!query) return true;
  // Match whole words by prefix, so "rsa" does not match inside "adversarial".
  const words = [entry.question, entry.category, entry.verdict, verdictStyle(entry.verdict).label, entry.model.recommended_algorithm]
    .join(' ')
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean);
  return query
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .every((term) => words.some((word) => word.startsWith(term)));
}

function EntryCard({ entry }: { entry: Entry }) {
  const v = verdictStyle(entry.verdict);
  const dissent = Object.entries(entry.dissent);
  const refinement = Object.entries(entry.refinement);
  return (
    <details id={entry.id} style={{ border: '1px solid #e2e8f0', borderRadius: '10px', background: '#fff', marginBottom: '0.75rem' }}>
      <summary style={{ cursor: 'pointer', padding: '0.9rem 1.1rem', display: 'flex', flexWrap: 'wrap', gap: '0.6rem', alignItems: 'center' }}>
        <span style={{ fontWeight: 600, color: '#0f172a', flex: '1 1 320px' }}>{entry.question}</span>
        <span style={{ fontSize: '0.75rem', color: '#64748b' }}>{entry.category}</span>
        <span style={{ fontSize: '0.78rem', fontWeight: 700, padding: '0.15rem 0.6rem', borderRadius: '999px', color: v.colour, background: v.bg, border: `1px solid ${v.border}` }}>
          {v.label}
        </span>
      </summary>
      <div style={{ padding: '0 1.1rem 1.1rem', fontSize: '0.9rem', color: '#334155', lineHeight: 1.6 }}>
        <p style={{ margin: '0 0 0.6rem' }}>
          <strong>Router verdict:</strong> {v.label} &middot; <strong>Platform:</strong> {entry.platform}
        </p>

        {(dissent.length > 0 || refinement.length > 0) && (
          <p style={{ margin: '0 0 0.6rem', padding: '0.5rem 0.75rem', background: dissent.length ? '#fff7ed' : '#f0fdf4', border: `1px solid ${dissent.length ? '#fed7aa' : '#bbf7d0'}`, borderRadius: '8px' }}>
            {dissent.length > 0 ? (
              <>
                <strong>The model disagreed:</strong> it proposed{' '}
                {dissent.map(([field, value]) => `${field} ${value}`).join(', ')}. The router&apos;s verdict stands; the
                disagreement is recorded, not applied.
              </>
            ) : (
              <>
                <strong>The model narrowed the router&apos;s answer:</strong>{' '}
                {refinement.map(([field, value]) => `${field} ${value}`).join(', ')}.
              </>
            )}
          </p>
        )}

        {entry.corrections.length > 0 && (
          <p style={{ margin: '0 0 0.6rem', padding: '0.5rem 0.75rem', background: '#fef2f2', border: '1px solid #fecaca', borderRadius: '8px' }}>
            <strong>Corrected for publication:</strong> this answer repeated{' '}
            {Array.from(new Set(entry.corrections.flatMap((c) => c.claims))).join(', ')}, a claim this
            repository has retracted. What was removed is marked where it stood; the reason is listed in{' '}
            <a href="https://github.com/WernerRall147/quantum-grand-challenges/blob/main/tooling/test_advantage_claims.py" style={{ color: '#b91c1c' }}>
              tooling/test_advantage_claims.py
            </a>.
          </p>
        )}

        <div style={{ overflowX: 'auto', margin: '0.5rem 0 0.9rem' }}>
          <table style={{ borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <caption style={{ textAlign: 'left', fontWeight: 600, paddingBottom: '0.3rem' }}>Deterministic filters</caption>
            <tbody>
              {Object.entries(entry.filters).map(([key, value]) => (
                <tr key={key}>
                  <th scope="row" style={{ textAlign: 'left', fontWeight: 400, padding: '0.2rem 1rem 0.2rem 0' }}>{FILTER_NAMES[key] ?? key}</th>
                  <td style={{ fontWeight: 600, color: value ? '#15803d' : '#b91c1c' }}>{value ? 'pass' : 'fail'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <p style={{ margin: '0 0 0.5rem' }}><strong>Recommended approach:</strong> {entry.model.recommended_algorithm}</p>
        <p style={{ margin: '0 0 0.5rem' }}><strong>Why:</strong> {entry.model.explanation}</p>
        {entry.model.red_flags?.length > 0 && (
          <>
            <p style={{ margin: '0.6rem 0 0.2rem', fontWeight: 600 }}>Red flags</p>
            <ul style={{ margin: '0 0 0.5rem', paddingLeft: '1.2rem' }}>
              {entry.model.red_flags.map((flag) => <li key={flag}>{flag}</li>)}
            </ul>
          </>
        )}
        {entry.model.hpc_alternative && <p style={{ margin: '0 0 0.5rem' }}><strong>HPC alternative:</strong> {entry.model.hpc_alternative}</p>}
        {entry.model.ai_alternative && <p style={{ margin: '0 0 0.5rem' }}><strong>AI alternative:</strong> {entry.model.ai_alternative}</p>}

        {entry.references.length > 0 && (
          <>
            <p style={{ margin: '0.6rem 0 0.2rem', fontWeight: 600 }}>References the model cited</p>
            <ul style={{ margin: 0, paddingLeft: '1.2rem', fontSize: '0.82rem' }}>
              {entry.references.map((ref) => (
                <li key={ref.text}>
                  {ref.text} <span style={{ color: ref.check === 'missing' ? '#b91c1c' : '#64748b' }}>({CHECK_LABEL[ref.check] ?? ref.check})</span>
                </li>
              ))}
            </ul>
          </>
        )}
        <p style={{ margin: '0.75rem 0 0', fontSize: '0.78rem', color: '#94a3b8' }}>
          Model: {entry.model_used} &middot; case <code>{entry.id}</code>
        </p>
      </div>
    </details>
  );
}

export default function LibraryPage() {
  const [query, setQuery] = useState('');
  const [verdict, setVerdict] = useState('');

  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get('q');
    if (q) setQuery(q);
  }, []);

  const verdicts = useMemo(() => Array.from(new Set(library.entries.map((e) => e.verdict))).sort(), []);
  const shown = library.entries.filter((e) => matches(e, query) && (!verdict || e.verdict === verdict));

  return (
    <>
      <Head>
        <title>Solution library | Quantum Grand Challenges</title>
        <meta name="description" content="Questions put to the Quantum Advantage Evaluator and what it answered: the router's verdict, the filters it applied, where the model disagreed, and which references could be checked." />
      </Head>

      <main style={{ maxWidth: '1000px', margin: '0 auto', padding: '2rem', fontFamily: 'system-ui, -apple-system, sans-serif' }}>
        <Link href="/evaluate/" style={{ color: '#0070f3', textDecoration: 'none', fontSize: '0.9rem' }}>
          &larr; Back to the Evaluator
        </Link>

        <h1 style={{ fontSize: '2.5rem', marginTop: '1rem', marginBottom: '0.5rem' }}>Solution library</h1>
        <p style={{ color: '#666', fontSize: '1.1rem', marginBottom: '1rem', maxWidth: '70ch' }}>
          Problems put to the Quantum Advantage Evaluator and what it answered. Search before you evaluate:
          your question may already be here.
        </p>

        <section aria-labelledby="about" style={{ padding: '1rem 1.25rem', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '10px', marginBottom: '1.5rem', fontSize: '0.9rem', color: '#475569', lineHeight: 1.6 }}>
          <h2 id="about" style={{ margin: '0 0 0.4rem', fontSize: '1rem', color: '#334155' }}>What this is, and is not</h2>
          <p style={{ margin: '0 0 0.4rem' }}>
            These are the evaluator&apos;s recorded answers to this repository&apos;s evaluation questions, run against
            the live service. Nothing a visitor typed is stored or shown here. The verdict is the deterministic
            router&apos;s; the model writes the explanation, and where it disagreed the disagreement is shown, not applied.
          </p>
          <p style={{ margin: 0 }}>
            The <strong>Adversarial</strong> questions are built to tempt a wrong answer. Answers are generated text:
            check the references before relying on one. Source: <code>{library.source.answers}</code>.
          </p>
        </section>

        <div role="search" style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
          <label htmlFor="library-search" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
            Search the library
          </label>
          <input
            id="library-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search, e.g. RSA, chemistry, portfolio"
            style={{ flex: '1 1 280px', padding: '0.6rem 0.8rem', border: '1px solid #cbd5e1', borderRadius: '8px', fontSize: '0.95rem' }}
          />
          <label htmlFor="library-verdict" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
            Filter by verdict
          </label>
          <select
            id="library-verdict"
            value={verdict}
            onChange={(e) => setVerdict(e.target.value)}
            style={{ padding: '0.6rem 0.8rem', border: '1px solid #cbd5e1', borderRadius: '8px', fontSize: '0.95rem' }}
          >
            <option value="">All verdicts</option>
            {verdicts.map((v) => (
              <option key={v} value={v}>{verdictStyle(v).label}</option>
            ))}
          </select>
        </div>

        <p aria-live="polite" style={{ fontSize: '0.85rem', color: '#64748b', margin: '0 0 0.75rem' }}>
          Showing {shown.length} of {library.entries.length}
        </p>

        {shown.map((entry) => <EntryCard key={entry.id} entry={entry} />)}

        {shown.length === 0 && (
          <div style={{ padding: '1.25rem 1.5rem', background: '#f8fafc', border: '1px dashed #cbd5e1', borderRadius: '10px' }}>
            <p style={{ margin: '0 0 0.75rem', color: '#475569' }}>Nothing matches. Ask the evaluator instead.</p>
            <Link href="/evaluate/" style={{ color: '#0070f3', fontWeight: 600, textDecoration: 'none' }}>Go to the Evaluator &rarr;</Link>
          </div>
        )}
      </main>
    </>
  );
}
