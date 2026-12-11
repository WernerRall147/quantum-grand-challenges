import type { GetStaticProps } from 'next';
import Head from 'next/head';
import Image from 'next/image';
import Link from 'next/link';
import { useState, type ReactNode } from 'react';
import { problemHighlights } from '../data/projectStatus';
import emulatorResults from '../data/emulatorResults.json';
import resourceEstimates from '../data/resourceEstimates.json';

const AZURE_FRIDAY_URL = 'https://www.youtube.com/watch?v=Aaa4DZNDDzw';
const REPO_URL = 'https://github.com/WernerRall147/quantum-grand-challenges';

// The walkthrough runs problems/archived/15_database_search/qsharp/HardwareKernel.qs:
// Grover over 4 qubits, 3 iterations, one marked item.
const DEMO_PROBLEM = '15_database_search';
const MARKED = '[0, 1, 1, 1]';
const SEARCH_SPACE = 16;
const ITERATIONS = 3;
const IDEAL_SHARE = Math.sin((2 * ITERATIONS + 1) * Math.asin(Math.sqrt(1 / SEARCH_SPACE))) ** 2;

const TARGET_NAMES: Record<string, string> = {
  'rigetti.sim.qvm': 'Rigetti QVM, the free simulator in step 3',
  'quantinuum.sim.h2-1e': 'Quantinuum H2 emulator, with a realistic noise model',
};

interface StoredRun {
  target: string;
  marked: number;
  shots: number;
}

interface HomeProps {
  demoRuns: StoredRun[];
  demoEstimate: { logical: number; physical: number } | null;
}

export default function Home({ demoRuns, demoEstimate }: HomeProps) {
  const basePath = process.env.NODE_ENV === 'production' ? '/quantum-grand-challenges' : '';
  const withBasePath = (path: string) => `${basePath}${path}`;
  const [showArchived, setShowArchived] = useState(false);
  const [query, setQuery] = useState('');

  const q = query.trim().toLowerCase();
  const matches = (p: { title: string; status: string; description: string }) =>
    !q || `${p.title} ${p.status} ${p.description}`.toLowerCase().includes(q);

  const active = problemHighlights.filter((p) => !p.status.toLowerCase().includes('archived') && matches(p));
  const archived = problemHighlights.filter((p) => p.status.toLowerCase().includes('archived') && matches(p));
  const totalMatches = active.length + archived.length;

  return (
    <>
      <Head>
        <title>Quantum Grand Challenges</title>
        <meta name="description" content="Systematic exploration of the world's most challenging scientific problems using quantum computing, AI and HPC" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <style>{`
          @media (max-width: 900px) {
            .qgc-layout { grid-template-columns: minmax(0, 1fr) !important; }
            .qgc-sidebar { position: static !important; order: -1; }
          }
          @keyframes orbit1 { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
          @keyframes orbit2 { from { transform: rotate(60deg); } to { transform: rotate(420deg); } }
          @keyframes orbit3 { from { transform: rotate(120deg); } to { transform: rotate(480deg); } }
          @keyframes pulse { 0%, 100% { opacity: 0.4; transform: scale(1); } 50% { opacity: 0.8; transform: scale(1.15); } }
          @keyframes float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-8px); } }
        `}</style>
      </Head>
      <div style={{ maxWidth: '1280px', margin: '0 auto', padding: '2rem', fontFamily: 'system-ui, -apple-system, sans-serif', color: '#1a1a2e' }}>

        {/* Hero  quantum-inspired animated background */}
        <header style={{
          textAlign: 'center', padding: '4rem 2rem 3rem', borderRadius: '16px', position: 'relative', overflow: 'hidden',
          background: 'linear-gradient(135deg, #0a0e27 0%, #1a1a4e 30%, #1e3a6e 60%, #0d1b3e 100%)',
          marginBottom: '1.5rem',
        }}>
          {/* Orbital rings */}
          <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none' }}>
            {[
              { size: 280, border: 'rgba(102,126,234,0.2)', dur: '20s', anim: 'orbit1', tilt: 'rotateX(70deg)' },
              { size: 360, border: 'rgba(118,75,162,0.15)', dur: '28s', anim: 'orbit2', tilt: 'rotateX(70deg) rotateZ(30deg)' },
              { size: 440, border: 'rgba(59,130,246,0.1)', dur: '36s', anim: 'orbit3', tilt: 'rotateX(70deg) rotateZ(-20deg)' },
            ].map((ring, i) => (
              <div key={i} style={{
                position: 'absolute', width: ring.size, height: ring.size, borderRadius: '50%',
                border: `1.5px solid ${ring.border}`, transform: ring.tilt,
                animation: `${ring.anim} ${ring.dur} linear infinite`,
              }}>
                {/* Orbiting dot */}
                <div style={{
                  position: 'absolute', top: -4, left: '50%', marginLeft: -4,
                  width: 8, height: 8, borderRadius: '50%',
                  background: i === 0 ? '#667eea' : i === 1 ? '#a855f7' : '#3b82f6',
                  boxShadow: `0 0 12px ${i === 0 ? '#667eea' : i === 1 ? '#a855f7' : '#3b82f6'}`,
                  animation: 'pulse 3s ease-in-out infinite',
                }} />
              </div>
            ))}
            {/* Center glow */}
            <div style={{
              width: 120, height: 120, borderRadius: '50%', position: 'absolute',
              background: 'radial-gradient(circle, rgba(102,126,234,0.25) 0%, rgba(102,126,234,0.05) 60%, transparent 80%)',
              animation: 'pulse 4s ease-in-out infinite',
            }} />
          </div>

          {/* Hex grid dots */}
          <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none', opacity: 0.15 }}>
            {Array.from({ length: 30 }).map((_, i) => (
              <div key={i} style={{
                position: 'absolute',
                left: `${10 + (i % 10) * 9}%`,
                top: `${8 + Math.floor(i / 10) * 35 + (i % 2 ? 15 : 0)}%`,
                width: 3, height: 3, borderRadius: '50%', background: '#667eea',
                animation: `float ${2 + (i % 3)}s ease-in-out ${(i * 0.2) % 2}s infinite`,
              }} />
            ))}
          </div>

          {/* Content */}
          <div style={{ position: 'relative', zIndex: 1 }}>
            <h1 style={{ fontSize: '2.8rem', marginBottom: '0.75rem', letterSpacing: '-0.02em', color: 'white' }}>
              Quantum Grand Challenges
            </h1>
            <p style={{ fontSize: '1.2rem', color: '#b4bcd0', maxWidth: '700px', margin: '0 auto 2rem', lineHeight: 1.6 }}>
              Systematic exploration of the world&apos;s most challenging scientific problems using quantum computing, AI and HPC
            </p>
            <div style={{ display: 'flex', gap: '1rem', justifyContent: 'center', flexWrap: 'wrap' }}>
              <Link href="/evaluate/" style={{ padding: '0.8rem 2rem', background: 'linear-gradient(135deg, #667eea, #764ba2)', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, fontSize: '1.05rem', boxShadow: '0 4px 15px rgba(102,126,234,0.4)' }}>
                Evaluate Your Problem &rarr;
              </Link>
              <Link href="/compare/" style={{ padding: '0.8rem 2rem', background: 'rgba(255,255,255,0.1)', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, fontSize: '1.05rem', border: '1px solid rgba(255,255,255,0.2)', backdropFilter: 'blur(4px)' }}>
                Compare All Problems
              </Link>
              <Link href="/architecture/" style={{ padding: '0.8rem 2rem', background: 'rgba(255,255,255,0.1)', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, fontSize: '1.05rem', border: '1px solid rgba(255,255,255,0.2)', backdropFilter: 'blur(4px)' }}>
                Architecture
              </Link>
              <Link href="/library/" style={{ padding: '0.8rem 2rem', background: 'rgba(255,255,255,0.1)', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, fontSize: '1.05rem', border: '1px solid rgba(255,255,255,0.2)', backdropFilter: 'blur(4px)' }}>
                Solution Library
              </Link>
              <Link href="/quantum-safety/" style={{ padding: '0.8rem 2rem', background: 'rgba(255,255,255,0.1)', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, fontSize: '1.05rem', border: '1px solid rgba(255,255,255,0.2)', backdropFilter: 'blur(4px)' }}>
                Quantum Safety
              </Link>
            </div>
          </div>
        </header>

        {/* Featured */}
        <section aria-label="Featured" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(300px, 100%), 1fr))', gap: '1rem', marginBottom: '2rem' }}>
          <a href={AZURE_FRIDAY_URL} target="_blank" rel="noopener noreferrer" style={{
            display: 'flex', alignItems: 'center', gap: '1.25rem', padding: '1.25rem 1.5rem', borderRadius: '12px',
            background: '#0f172a', color: 'white', textDecoration: 'none',
          }}>
            <span aria-hidden="true" style={{
              flex: '0 0 auto', width: 64, height: 64, borderRadius: '50%', background: 'linear-gradient(135deg, #667eea, #764ba2)',
              display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '1.5rem', paddingLeft: 4,
              boxShadow: '0 4px 15px rgba(102,126,234,0.4)',
            }}>
              &#9654;
            </span>
            <span>
              <span style={{ display: 'block', fontSize: '0.75rem', letterSpacing: '0.08em', textTransform: 'uppercase', color: '#a5b4fc' }}>Azure Friday</span>
              <span style={{ display: 'block', fontSize: '1.15rem', fontWeight: 700, margin: '0.15rem 0' }}>Watch the evaluator on Azure Friday</span>
              <span style={{ display: 'block', fontSize: '0.85rem', color: '#cbd5e1' }}>
                &ldquo;Quantum Advantage&rdquo;, on the Microsoft Azure Developers YouTube channel &rarr;
              </span>
            </span>
          </a>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', padding: '1rem 1.5rem', borderRadius: '12px', background: '#f8fafc', border: '1px solid #e2e8f0' }}>
            <Image
              src={withBasePath('/images/hackathon-2026-top10.png')}
              alt="Microsoft Hackathon 2026 badge: Top 10% Projects, Ambient Agent Challenge"
              width={88} height={88} style={{ flex: '0 0 auto' }} unoptimized
            />
            <div>
              <div style={{ fontSize: '0.75rem', letterSpacing: '0.08em', textTransform: 'uppercase', color: '#64748b' }}>Microsoft Global Hackathon 2026</div>
              <div style={{ fontSize: '1.15rem', fontWeight: 700, margin: '0.15rem 0' }}>Top 10% of judged projects</div>
              <div style={{ fontSize: '0.85rem', color: '#475569' }}>The Quantum Advantage Evaluator, recognised in the Ambient Agent Challenge.</div>
            </div>
          </div>
        </section>

        {/* Two-column layout: content + sidebar */}
        <div className="qgc-layout" style={{ display: 'grid', gridTemplateColumns: '1fr 280px', gap: '2.5rem', alignItems: 'start' }}>
        <main>

        {/* Troyer Filters */}
        <section style={{ padding: '1.5rem 2rem', background: '#f8fafc', borderRadius: '12px', border: '1px solid #e2e8f0' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.4rem' }}>Troyer Utility-Scale Filters</h2>
          <p style={{ color: '#64748b', margin: '0.25rem 0 1rem', fontSize: '0.95rem' }}>
            Every problem is evaluated against Dr. Matthias Troyer&apos;s utility-scale filters. Only problems that pass <strong>all six</strong> are classified as active candidates for quantum advantage.
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(180px, 100%), 1fr))', gap: '0.75rem' }}>
            {[
              { id: 'F1', q: 'Proven speedup?', kill: 'VQE/QAOA fail' },
              { id: 'F2', q: 'I/O survives?', kill: 'O(N) loading erases gain' },
              { id: 'F3', q: 'QEC survives?', kill: 'Overhead kills quadratic' },
              { id: 'F4', q: 'Naturally quantum?', kill: 'Feynman criterion' },
              { id: 'F5', q: 'Crossover feasible?', kill: 'Realistic problem size' },
              { id: 'F6', q: 'Guiding state preparable?', kill: 'Single-reference: coupled cluster already wins' },
            ].map((f) => (
              <div key={f.id} style={{ background: 'white', borderRadius: '8px', padding: '0.75rem 1rem', border: '1px solid #e2e8f0' }}>
                <strong style={{ color: '#334155' }}>{f.id}</strong>
                <div style={{ fontSize: '0.9rem', color: '#475569', marginTop: '0.25rem' }}>{f.q}</div>
                <div style={{ fontSize: '0.8rem', color: '#94a3b8', marginTop: '0.15rem' }}>{f.kill}</div>
              </div>
            ))}
          </div>
        </section>

        {/* Problem search */}
        <section style={{ marginTop: '2.5rem' }}>
          <label htmlFor="problem-search" style={{ display: 'block', fontSize: '0.85rem', color: '#64748b', marginBottom: '0.4rem' }}>
            Search problems by name, algorithm, status or description
          </label>
          <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
            <input
              id="problem-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. QPE, catalysis, archived, I/O limited"
              style={{
                flex: 1, padding: '0.7rem 1rem', fontSize: '0.95rem', borderRadius: '8px',
                border: '2px solid #e5e7eb', fontFamily: 'inherit', outline: 'none',
              }}
              onFocus={(e) => { e.currentTarget.style.borderColor = '#667eea'; }}
              onBlur={(e) => { e.currentTarget.style.borderColor = '#e5e7eb'; }}
            />
            {q && (
              <button
                type="button"
                onClick={() => setQuery('')}
                style={{ padding: '0.7rem 1rem', fontSize: '0.9rem', background: '#f1f5f9', border: '1px solid #e2e8f0', borderRadius: '8px', cursor: 'pointer', color: '#334155' }}
              >
                Clear
              </button>
            )}
          </div>
          {q && (
            <p style={{ margin: '0.6rem 0 0', fontSize: '0.85rem', color: '#64748b' }}>
              {totalMatches === 0
                ? 'No problems match that search.'
                : `${totalMatches} match${totalMatches === 1 ? '' : 'es'}: ${active.length} active, ${archived.length} archived.`}
            </p>
          )}
        </section>

        {/* Active Problems */}
        <section style={{ marginTop: '2.5rem' }}>
          <h2 style={{ fontSize: '1.4rem' }}>
            Active Problems
            <span style={{ fontSize: '0.9rem', fontWeight: 400, color: '#64748b', marginLeft: '0.5rem' }}>
              {q ? `${active.length} matching` : `${active.length} pass all Troyer filters`}
            </span>
          </h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(320px, 100%), 1fr))', gap: '1rem', marginTop: '1rem' }}>
            {active.map((p) => (
              <ProblemCard key={p.title} {...p} />
            ))}
          </div>
        </section>

        {/* Archived Problems */}
        <section style={{ marginTop: '2.5rem' }}>
          <button
            type="button"
            onClick={() => setShowArchived(!showArchived)}
            style={{
              background: 'none', border: 'none', cursor: 'pointer', padding: 0,
              fontSize: '1.4rem', fontWeight: 700, color: '#1a1a2e', display: 'flex', alignItems: 'center', gap: '0.5rem',
            }}
          >
            Archived Problems
            <span style={{ fontSize: '0.9rem', fontWeight: 400, color: '#94a3b8' }}>
              {archived.length} &mdash; {q ? 'matching' : 'Troyer filter failures'}
            </span>
            <span style={{ fontSize: '0.8rem', color: '#94a3b8', marginLeft: '0.25rem' }}>
              {showArchived || q ? '▼' : '▶'}
            </span>
          </button>
          {(showArchived || !!q) && (
            <div style={{ marginTop: '1rem', display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(320px, 100%), 1fr))', gap: '0.75rem' }}>
              {archived.map((p) => (
                <div key={p.title} style={{ padding: '1rem', border: '1px solid #e5e7eb', borderRadius: '8px', background: '#fafafa' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ color: '#374151' }}>{p.title}</strong>
                    <span style={{ background: '#f1f5f9', color: '#64748b', fontSize: '0.7rem', fontWeight: 600, borderRadius: '999px', padding: '0.15rem 0.5rem' }}>Archived</span>
                  </div>
                  <p style={{ color: '#6b7280', fontSize: '0.85rem', margin: '0.4rem 0 0' }}>{p.description}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Key Numbers */}
        <section style={{ marginTop: '2.5rem', padding: '1.5rem 2rem', background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)', borderRadius: '12px', color: 'white' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(150px, 100%), 1fr))', gap: '1.5rem', textAlign: 'center' }}>
            {[
              { val: '9', label: 'Active problems' },
              { val: '120+', label: 'Azure Quantum runs' },
              { val: '80', label: 'Resource estimates' },
              { val: '47', label: 'Algorithms indexed' },
              { val: '6', label: 'Troyer filters' },
            ].map((s) => (
              <div key={s.label}>
                <div style={{ fontSize: '2rem', fontWeight: 700 }}>{s.val}</div>
                <div style={{ fontSize: '0.85rem', color: '#e0e7ff' }}>{s.label}</div>
              </div>
            ))}
          </div>
        </section>

        {/* Research */}
        <section style={{ marginTop: '2.5rem', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(280px, 100%), 1fr))', gap: '1.5rem' }}>
          <div style={{ padding: '1.5rem', border: '1px solid #d1fae5', borderRadius: '10px', background: '#f0fdf4' }}>
            <h3 style={{ marginTop: 0, color: '#166534' }}>Methodology Paper</h3>
            <p style={{ color: '#374151', fontSize: '0.9rem' }}>
              Covers the maturity gate model, Troyer utility-scale filters, 9 algorithm families, automated CI validation, and Azure Quantum integration.
            </p>
            <a href="https://github.com/WernerRall147/quantum-grand-challenges/blob/main/docs/paper/methodology-paper.md" style={{ color: '#166534', fontWeight: 600, textDecoration: 'none' }}>
              Read Paper &rarr;
            </a>
          </div>
          <div style={{ padding: '1.5rem', border: '1px solid #d1fae5', borderRadius: '10px', background: '#f0fdf4' }}>
            <h3 style={{ marginTop: 0, color: '#166534' }}>Cite This Work</h3>
            <pre style={{ background: '#dcfce7', padding: '0.75rem', borderRadius: '6px', fontSize: '0.75rem', overflow: 'auto', margin: '0.5rem 0 0' }}>{`@software{rall2026quantum,
  author = {Rall, Werner},
  title = {Quantum Grand Challenges},
  year = {2026},
  doi = {10.5281/zenodo.19222020}
}`}</pre>
          </div>
        </section>

        {/* Try it end to end */}
        <section id="try-it" style={{ marginTop: '2.5rem' }}>
          <h2 style={{ fontSize: '1.4rem', marginBottom: '0.25rem' }}>Try it end to end</h2>
          <p style={{ color: '#475569', fontSize: '0.95rem', margin: '0.25rem 0 0', lineHeight: 1.6 }}>
            The Azure Friday demo in four steps you can run yourself: Grover&apos;s search over {SEARCH_SPACE} items for
            the one marked item, <code>{MARKED}</code>. The answer is known before you start, so you can tell whether a
            run worked.
          </p>
          <ol role="list" style={{ listStyle: 'none', padding: 0, margin: '1rem 0 0', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(280px, 100%), 1fr))', gap: '1rem' }}>
            <Step n={1} title="Ask the evaluator">
              <p style={{ margin: '0 0 0.5rem' }}>Paste the demo question into the evaluator:</p>
              <blockquote style={{ margin: '0 0 0.5rem', padding: '0.6rem 0.9rem', background: '#f5f3ff', borderLeft: '3px solid #764ba2', borderRadius: '4px', color: '#1a1a2e' }}>
                Search an unsorted database of 10 million records for a matching entry
              </blockquote>
              <p style={{ margin: '0 0 0.75rem' }}>
                It answers <code>HPC_PREFERRED</code>: the best quantum algorithm for the job offers only a polynomial
                speedup.
              </p>
              <Link href="/evaluate/" style={{ color: '#5b21b6', fontWeight: 600, textDecoration: 'none' }}>Open the evaluator &rarr;</Link>
            </Step>
            <Step n={2} title="Run it on your laptop">
              <CommandBlock commands={[
                `git clone ${REPO_URL}.git`,
                'cd quantum-grand-challenges',
                'pip install "qdk[azure]==1.31.0"',
                `python tooling/submit_one_kernel.py ${DEMO_PROBLEM} local --expect "0, 1, 1, 1"`,
              ]} />
              <p style={{ margin: '0.75rem 0 0' }}>
                Python 3.11 and no Azure account. It runs the kernel on the local simulator and prints how often each
                outcome came up in 100 shots.
              </p>
            </Step>
            <Step n={3} title="Run it on your Azure Quantum workspace">
              <p style={{ margin: '0 0 0.75rem' }}>
                <a href="https://learn.microsoft.com/azure/quantum/how-to-create-workspace" style={{ color: '#5b21b6' }}>Create a workspace</a>{' '}
                with Quick create, which adds the Rigetti provider, and copy the Resource ID from its Overview page.
              </p>
              <CommandBlock commands={[
                'az login',
                'az role assignment create --role "Quantum Workspace Data Contributor" --assignee "$(az ad signed-in-user show --query id -o tsv)" --scope "<your workspace resource ID>"',
                `python tooling/submit_one_kernel.py ${DEMO_PROBLEM} rigetti.sim.qvm --expect "0, 1, 1, 1" --resource-id "<your workspace resource ID>"`,
              ]} />
              <p style={{ margin: '0.75rem 0 0' }}>
                The second command gives you the{' '}
                <a href="https://learn.microsoft.com/azure/quantum/how-to-create-workspace#assign-data-access-roles-for-users-in-the-workspace" style={{ color: '#5b21b6' }}>Quantum Workspace Data Contributor</a>{' '}
                role. From 11 January 2027 Azure Quantum takes jobs only from holders of that role, and the
                Owner role does not include it. If you cannot assign roles, ask an Owner of the subscription to
                assign it to you.{' '}
                <code>rigetti.sim.qvm</code> is a{' '}
                <a href="https://learn.microsoft.com/azure/quantum/pricing#rigetti" style={{ color: '#5b21b6' }}>free target</a>;
                the workspace&apos;s storage account is billed as usual. With several subscriptions, run{' '}
                <code>az account set --subscription &lt;id&gt;</code> first.
              </p>
            </Step>
            <Step n={4} title="Read the result" wide>
              <table style={{ borderCollapse: 'collapse', width: '100%', maxWidth: '640px', fontSize: '0.9rem' }}>
                <caption style={{ textAlign: 'left', color: '#64748b', paddingBottom: '0.4rem' }}>
                  How often the marked item <code>{MARKED}</code> comes up
                </caption>
                <thead>
                  <tr style={{ borderBottom: '2px solid #e2e8f0', textAlign: 'left' }}>
                    <th scope="col" style={{ padding: '0.4rem 0.75rem 0.4rem 0' }}>Run</th>
                    <th scope="col" style={{ padding: '0.4rem 0' }}>Marked item</th>
                  </tr>
                </thead>
                <tbody>
                  <tr style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '0.4rem 0.75rem 0.4rem 0' }}>Random guessing</td>
                    <td>1 in {SEARCH_SPACE} ({Math.round(100 / SEARCH_SPACE)}%)</td>
                  </tr>
                  <tr style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '0.4rem 0.75rem 0.4rem 0' }}>Ideal, sin&sup2;({2 * ITERATIONS + 1} &middot; arcsin(1/{Math.sqrt(SEARCH_SPACE)}))</td>
                    <td>{(IDEAL_SHARE * 100).toFixed(1)}%</td>
                  </tr>
                  {demoRuns.map((run) => (
                    <tr key={run.target} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={{ padding: '0.4rem 0.75rem 0.4rem 0' }}>{TARGET_NAMES[run.target] ?? run.target}, stored run</td>
                      <td>{run.marked} of {run.shots} shots</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p style={{ margin: '0.9rem 0 0' }}>
                Your run should look like these: the marked item far ahead of the other {SEARCH_SPACE - 1} outcomes, and
                close to the ideal on a simulator. The noisy emulator falls well short of the ideal on a circuit of four
                qubits, which is why fault tolerance is not optional
                {demoEstimate && (
                  <>
                    : a fault-tolerant version of this search is estimated at {demoEstimate.logical} logical and{' '}
                    {demoEstimate.physical.toLocaleString('en-US')} physical qubits
                  </>
                )}
                .
              </p>
              <p style={{ margin: '0.6rem 0 0' }}>
                Even a perfect run is no case for quantum. Grover&apos;s speedup is quadratic, so this problem is archived
                as HPC-preferred: the algorithm working is not the same as it being worth it.
              </p>
              <p style={{ margin: '0.6rem 0 0' }}>
                <a href={`${REPO_URL}/blob/main/problems/archived/${DEMO_PROBLEM}/azure_runs/2026-09-02-grover-h2-1e/README.md`} style={{ color: '#5b21b6', fontWeight: 600, textDecoration: 'none' }}>
                  Every shot of a later H2 emulator run, explained &rarr;
                </a>
                <span aria-hidden="true" style={{ color: '#cbd5e1', margin: '0 0.6rem' }}>|</span>
                <Link href={`/problems/${DEMO_PROBLEM}/`} style={{ color: '#5b21b6', fontWeight: 600, textDecoration: 'none' }}>
                  Problem page &rarr;
                </Link>
              </p>
            </Step>
          </ol>
          <p style={{ color: '#64748b', fontSize: '0.85rem', margin: '1rem 0 0' }}>
            More ways in:{' '}
            <a href={`${REPO_URL}#run-a-problem`} style={{ color: '#667eea' }}>run any of the 20 problems</a>,{' '}
            <a href={`${REPO_URL}#cli-evaluator`} style={{ color: '#667eea' }}>evaluate from the command line</a>, or{' '}
            <a href={`${REPO_URL}#self-host-the-evaluator`} style={{ color: '#667eea' }}>self-host the evaluator</a> on
            your own Azure AI Search and OpenAI resources.
          </p>
        </section>
        </main>

        {/* Contributor Sidebar */}
        <aside className="qgc-sidebar" style={{ position: 'sticky', top: '2rem', alignSelf: 'start' }}>
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '12px', overflow: 'hidden', background: 'white' }}>
            {/* Profile header */}
            <div style={{ background: 'linear-gradient(135deg, #667eea, #764ba2)', padding: '1.5rem', textAlign: 'center' }}>
              <div style={{
                width: '90px', height: '90px', borderRadius: '50%', border: '3px solid white',
                margin: '0 auto 0.75rem', overflow: 'hidden', background: '#e2e8f0',
              }}>
                <Image src={withBasePath('/images/profile.jpg')} alt="Werner Rall" width={90} height={90} style={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} unoptimized />
              </div>
              <h3 style={{ margin: 0, color: 'white', fontSize: '1.1rem' }}>Werner Rall</h3>
              <p style={{ margin: '0.25rem 0 0', color: '#e0e7ff', fontSize: '0.8rem', fontStyle: 'italic' }}>
                Azure, AI, Quantum Computing, DevOps
              </p>
            </div>

            {/* Bio */}
            <div style={{ padding: '1rem 1.25rem', fontSize: '0.82rem', color: '#475569', lineHeight: 1.5 }}>
              <p style={{ margin: '0 0 0.75rem' }}>
                Cloud enthusiast who learned computers without the internet, growing up on a farm in South Africa. Today I focus on Azure, AI, Quantum Computing, and DevOps.
              </p>
              <p style={{ margin: 0, color: '#64748b', fontSize: '0.78rem' }}>🧠 Neurodivergent</p>
            </div>

            {/* Quantum Education */}
            <div style={{ padding: '0 1.25rem 1rem', borderTop: '1px solid #f1f5f9' }}>
              <h4 style={{ fontSize: '0.8rem', color: '#5b21b6', margin: '0.75rem 0 0.5rem', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                ⚛ Quantum Education
              </h4>
              <ul style={{ margin: 0, padding: '0 0 0 1rem', fontSize: '0.78rem', color: '#374151', lineHeight: 1.6 }}>
                <li>MITx: Introduction to Quantum Computing</li>
                <li>MITx: Quantum Algorithms for Cybersecurity, Chemistry, and Optimization</li>
              </ul>
            </div>

            {/* Links */}
            <div style={{ padding: '0 1.25rem 1.25rem', display: 'grid', gap: '0.4rem' }}>
              {[
                { label: 'GitHub', href: 'https://github.com/WernerRall147', icon: '💻' },
                { label: 'LinkedIn', href: 'https://www.linkedin.com/in/werner-rall/', icon: '🔗' },
                { label: 'X / Twitter', href: 'https://twitter.com/werneragent47', icon: '🐦' },
                { label: 'YouTube', href: 'https://www.youtube.com/@ralltheory411', icon: '🎬' },
                { label: 'Blog', href: 'https://aka.ms/wernerrall', icon: '📝' },
                { label: 'Azure & Quantum Updates', href: 'https://aka.ms/theazureupdate', icon: '🌐' },
                { label: 'Credly Badges', href: 'https://www.credly.com/users/werner-rall/badges', icon: '🏆' },
                { label: 'MS Learn', href: 'https://learn.microsoft.com/en-us/users/wernerrall147/', icon: '🎓' },
                { label: 'Quantum Grand Challenges', href: 'https://aka.ms/quantum-grand-challenges/', icon: '⚛️' },
              ].map((link) => (
                <a key={link.label} href={link.href} target="_blank" rel="noopener noreferrer" style={{
                  display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.35rem 0.6rem',
                  background: '#f8fafc', borderRadius: '6px', textDecoration: 'none',
                  color: '#334155', fontSize: '0.78rem', transition: 'background 0.15s',
                }}
                onMouseEnter={(e) => e.currentTarget.style.background = '#e0e7ff'}
                onMouseLeave={(e) => e.currentTarget.style.background = '#f8fafc'}
                >
                  <span>{link.icon}</span>
                  <span>{link.label}</span>
                </a>
              ))}
            </div>

            {/* Scam Shield */}
            <div style={{ padding: '0 1.25rem 1.25rem', borderTop: '1px solid #f1f5f9' }}>
              <a href="https://www.scamshield.co.za" target="_blank" rel="noopener noreferrer" style={{
                display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.4rem 0.6rem',
                background: '#fef3c7', borderRadius: '6px', textDecoration: 'none',
                color: '#92400e', fontSize: '0.78rem',
              }}>
                <span>🛡️</span>
                <span>ScamShield  Protect online users</span>
              </a>
            </div>
          </div>
        </aside>
        </div>

        {/* Footer */}
        <footer style={{ marginTop: '4rem', padding: '1.5rem 0', borderTop: '1px solid #e2e8f0', textAlign: 'center', color: '#94a3b8', fontSize: '0.9rem' }}>
          <p style={{ margin: '0 0 0.5rem' }}>
            Built with Q#, Python, and Next.js &middot; AGPL-3.0 &middot;{' '}
            <a href="https://doi.org/10.5281/zenodo.19222020" style={{ color: '#667eea', textDecoration: 'none' }}>DOI: 10.5281/zenodo.19222020</a>
          </p>
          <a href="https://github.com/WernerRall147/quantum-grand-challenges" style={{ color: '#667eea', textDecoration: 'none' }}>
            View on GitHub &rarr;
          </a>
          <span aria-hidden="true" style={{ margin: '0 0.75rem' }}>&middot;</span>
          <a href={AZURE_FRIDAY_URL} target="_blank" rel="noopener noreferrer" style={{ color: '#667eea', textDecoration: 'none' }}>
            Watch on Azure Friday &rarr;
          </a>
        </footer>
      </div>
    </>
  );
}

function ProblemCard({ title, status, description, href }: { title: string; status: string; description: string; href: string }) {
  const match = href.match(/problems\/(\d{2}_[a-z_]+)/);
  const detailHref = match ? `/problems/${match[1]}/` : href;
  const algo = status.match(/- (\w[\w\s/]+)/)?.[1]?.trim() || '';

  return (
    <Link href={detailHref} style={{ textDecoration: 'none', color: 'inherit' }}>
      <div style={{
        padding: '1.25rem', border: '1px solid #e2e8f0', borderRadius: '10px', background: 'white',
        transition: 'box-shadow 0.2s', cursor: 'pointer', height: '100%',
      }}
      onMouseEnter={(e) => e.currentTarget.style.boxShadow = '0 4px 16px rgba(0,0,0,0.08)'}
      onMouseLeave={(e) => e.currentTarget.style.boxShadow = 'none'}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ margin: 0, fontSize: '1.1rem' }}>{title}</h3>
          {algo && (
            <span style={{ background: '#ede9fe', color: '#5b21b6', fontSize: '0.7rem', fontWeight: 700, borderRadius: '999px', padding: '0.15rem 0.55rem', whiteSpace: 'nowrap' }}>
              {algo}
            </span>
          )}
        </div>
        <p style={{ color: '#64748b', fontSize: '0.85rem', margin: '0.5rem 0 0', lineHeight: 1.5 }}>{description}</p>
      </div>
    </Link>
  );
}

function Step({ n, title, wide, children }: { n: number; title: string; wide?: boolean; children: ReactNode }) {
  return (
    <li style={{
      padding: '1.25rem', border: '1px solid #e2e8f0', borderRadius: '10px', background: 'white',
      gridColumn: wide ? '1 / -1' : undefined, fontSize: '0.9rem', color: '#475569', lineHeight: 1.6, minWidth: 0,
    }}>
      <h3 style={{ margin: '0 0 0.75rem', fontSize: '1.05rem', color: '#1a1a2e', display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
        <span aria-hidden="true" style={{
          flex: '0 0 auto', width: 26, height: 26, borderRadius: '50%', background: 'linear-gradient(135deg, #667eea, #764ba2)',
          color: 'white', fontSize: '0.8rem', display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        }}>
          {n}
        </span>
        {title}
      </h3>
      {children}
    </li>
  );
}

function CommandBlock({ commands }: { commands: string[] }) {
  return (
    <pre style={{ margin: 0, background: '#0f172a', color: '#e2e8f0', borderRadius: '8px', padding: '1rem', fontSize: '0.8rem', lineHeight: 1.6, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
      <code style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace' }}>{commands.join('\n')}</code>
    </pre>
  );
}

// Read at build time, so the walkthrough cannot quote numbers its data no longer holds.
export const getStaticProps: GetStaticProps<HomeProps> = async () => {
  type Histogram = { target: string; shots: number; histogram: { outcome: string; count: number }[] };
  const stored = emulatorResults as unknown as Record<string, Record<string, Histogram>>;
  const demoRuns = ['rigetti_qvm', 'quantinuum_h2_1e'].flatMap((source) => {
    const run = stored[source]?.[DEMO_PROBLEM];
    const hit = run?.histogram.find((h) => h.outcome === MARKED);
    return run && hit ? [{ target: run.target, marked: hit.count, shots: run.shots }] : [];
  });

  const estimate = (resourceEstimates as Record<string, { logicalQubits?: number; physicalQubits?: number }>)[DEMO_PROBLEM];
  const demoEstimate = estimate?.logicalQubits && estimate?.physicalQubits
    ? { logical: estimate.logicalQubits, physical: estimate.physicalQubits }
    : null;

  return { props: { demoRuns, demoEstimate } };
};
