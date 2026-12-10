import Head from 'next/head';
import Link from 'next/link';
import safety from '../data/quantumSafety.json';

type SourceId = keyof typeof safety.sources;

const SOURCE_IDS = Object.keys(safety.sources);

function Sources({ ids }: { ids: string[] }) {
  if (!ids.length) return null;
  return (
    <span style={{ fontSize: '0.8rem', color: '#64748b' }}>
      {' '}
      {ids.map((id) => {
        const source = safety.sources[id as SourceId];
        return (
          <a
            key={id}
            href={source.url}
            title={source.title}
            target="_blank"
            rel="noopener noreferrer"
            style={{ color: '#2563eb', textDecoration: 'none', marginRight: '0.35rem' }}
          >
            [{SOURCE_IDS.indexOf(id) + 1}]<span style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}> {source.title}</span>
          </a>
        );
      })}
    </span>
  );
}

const card = { padding: '1.1rem 1.25rem', background: '#ffffff', border: '1px solid #e2e8f0', borderRadius: '10px' };
const th = { textAlign: 'left' as const, padding: '0.55rem 0.75rem', borderBottom: '2px solid #e2e8f0', fontSize: '0.8rem', textTransform: 'uppercase' as const, letterSpacing: '0.04em', color: '#475569' };
const td = { padding: '0.6rem 0.75rem', borderBottom: '1px solid #f1f5f9', fontSize: '0.9rem', color: '#334155', verticalAlign: 'top' as const };

export default function QuantumSafetyPage() {
  return (
    <>
      <Head>
        <title>Quantum safety | Quantum Grand Challenges</title>
        <meta name="description" content="What quantum computers would break, the NIST post-quantum standards, migration deadlines with their scope, and Microsoft's platform guidance for Windows and .NET. Every line is sourced." />
      </Head>

      <main style={{ maxWidth: '1000px', margin: '0 auto', padding: '2rem', fontFamily: 'system-ui, -apple-system, sans-serif' }}>
        <Link href="/" style={{ color: '#0070f3', textDecoration: 'none', fontSize: '0.9rem' }}>
          &larr; Home
        </Link>

        <h1 style={{ fontSize: '2.5rem', marginTop: '1rem', marginBottom: '0.5rem' }}>Quantum safety</h1>
        <p style={{ color: '#666', fontSize: '1.1rem', marginBottom: '0.5rem', maxWidth: '70ch' }}>
          What a future quantum computer would break, the standards that replace it, the deadlines that apply
          and what Microsoft&apos;s platforms support today. Every line links to its source.
        </p>
        <p style={{ color: '#94a3b8', fontSize: '0.85rem', marginBottom: '2rem' }}>
          Sources last checked {safety.reviewed}. Data: <code>website/data/quantumSafety.json</code>.
        </p>

        <section aria-labelledby="bottom-line" style={{ padding: '1.25rem 1.5rem', background: '#fff7ed', border: '1px solid #fed7aa', borderRadius: '10px', marginBottom: '2.5rem' }}>
          <h2 id="bottom-line" style={{ marginTop: 0, fontSize: '1.15rem', color: '#9a3412' }}>The bottom line</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem', color: '#7c2d12', fontSize: '0.95rem', lineHeight: 1.6 }}>
            {safety.bottom_line.map((item) => (
              <li key={item.text} style={{ marginBottom: '0.4rem' }}>
                {item.text}
                <Sources ids={item.sources} />
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="threats" style={{ marginBottom: '2.5rem' }}>
          <h2 id="threats" style={{ fontSize: '1.4rem' }}>What is at risk</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem' }}>
            {safety.threats.map((threat) => (
              <div key={threat.family} style={card}>
                <h3 style={{ margin: '0 0 0.5rem', fontSize: '1rem', color: '#0f172a' }}>{threat.family}</h3>
                <p style={{ margin: '0 0 0.5rem', fontSize: '0.9rem', color: '#334155', lineHeight: 1.55 }}>
                  {threat.effect}
                  {!threat.estimate && <Sources ids={threat.sources} />}
                </p>
                {threat.estimate && (
                  <>
                    <p style={{ margin: '0 0 0.5rem', fontSize: '0.9rem', color: '#334155', lineHeight: 1.55 }}>
                      {threat.estimate}
                      <Sources ids={threat.sources} />
                    </p>
                    <p style={{ margin: 0, fontSize: '0.82rem', color: '#64748b', lineHeight: 1.5 }}>
                      <strong>Assumes:</strong> {threat.conditions}
                    </p>
                  </>
                )}
              </div>
            ))}
          </div>
        </section>

        <section aria-labelledby="standards" style={{ marginBottom: '2.5rem' }}>
          <h2 id="standards" style={{ fontSize: '1.4rem' }}>The replacements: NIST post-quantum standards</h2>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th scope="col" style={th}>Standard</th>
                  <th scope="col" style={th}>Algorithm</th>
                  <th scope="col" style={th}>Used for</th>
                  <th scope="col" style={th}>Status</th>
                </tr>
              </thead>
              <tbody>
                {safety.standards.map((s) => (
                  <tr key={s.id}>
                    <td style={{ ...td, fontWeight: 600 }}>{s.id}</td>
                    <td style={td}>{s.name}</td>
                    <td style={td}>{s.purpose}</td>
                    <td style={td}>
                      {s.status}
                      <Sources ids={s.sources} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="timelines" style={{ marginBottom: '2.5rem' }}>
          <h2 id="timelines" style={{ fontSize: '1.4rem' }}>Deadlines, with their scope</h2>
          <p style={{ color: '#64748b', fontSize: '0.9rem', maxWidth: '75ch', lineHeight: 1.6 }}>
            A deadline means little without the systems it covers. These are migration deadlines and product
            targets, not predictions of when a quantum computer will break anything.
          </p>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th scope="col" style={th}>By</th>
                  <th scope="col" style={th}>Who</th>
                  <th scope="col" style={th}>What</th>
                  <th scope="col" style={th}>Applies to</th>
                </tr>
              </thead>
              <tbody>
                {safety.timelines.map((t) => (
                  <tr key={`${t.who}-${t.date}-${t.what}`}>
                    <td style={{ ...td, fontWeight: 600, whiteSpace: 'nowrap' }}>{t.date}</td>
                    <td style={td}>{t.who}</td>
                    <td style={td}>
                      {t.what}
                      <Sources ids={t.sources} />
                    </td>
                    <td style={td}>{t.scope}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="platform" style={{ marginBottom: '2.5rem' }}>
          <h2 id="platform" style={{ fontSize: '1.4rem' }}>Windows and .NET: what you can use today</h2>
          <p style={{ color: '#64748b', fontSize: '0.9rem', maxWidth: '75ch', lineHeight: 1.6 }}>
            From Microsoft Learn and Microsoft&apos;s announcements. Check the linked page before you depend on a
            status: previews change.
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1rem' }}>
            {safety.platform.map((p) => (
              <div key={p.product} style={card}>
                <h3 style={{ margin: 0, fontSize: '1rem', color: '#0f172a' }}>{p.product}</h3>
                <div style={{ display: 'inline-block', margin: '0.4rem 0 0.6rem', padding: '0.15rem 0.55rem', borderRadius: '999px', background: '#eff6ff', color: '#1e40af', fontSize: '0.78rem', fontWeight: 600 }}>
                  {p.status}
                </div>
                <p style={{ margin: 0, fontSize: '0.88rem', color: '#334155', lineHeight: 1.55 }}>
                  {p.detail}
                  <Sources ids={p.sources} />
                </p>
              </div>
            ))}
          </div>
        </section>

        <section aria-labelledby="first-steps" style={{ marginBottom: '2.5rem' }}>
          <h2 id="first-steps" style={{ fontSize: '1.4rem' }}>Where to start</h2>
          <p style={{ color: '#334155', fontSize: '0.95rem', maxWidth: '75ch', lineHeight: 1.6 }}>
            {safety.first_steps.intro}
            <Sources ids={safety.first_steps.sources} />
          </p>
          <ol style={{ color: '#334155', fontSize: '0.95rem', lineHeight: 1.8, paddingLeft: '1.2rem', maxWidth: '75ch' }}>
            {safety.first_steps.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <p style={{ color: '#334155', fontSize: '0.95rem', maxWidth: '75ch', lineHeight: 1.6 }}>{safety.first_steps.priority}</p>
        </section>

        <section aria-labelledby="repository" style={{ padding: '1.25rem 1.5rem', background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: '10px' }}>
          <h2 id="repository" style={{ marginTop: 0, fontSize: '1.15rem', color: '#1e3a8a' }}>In this repository</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem', color: '#1e40af', fontSize: '0.92rem', lineHeight: 1.6 }}>
            {safety.repository.map((item) => (
              <li key={item.title} style={{ marginBottom: '0.4rem' }}>
                {item.href.startsWith('/') ? (
                  <Link href={item.href} style={{ color: '#1d4ed8', fontWeight: 600 }}>{item.title}</Link>
                ) : (
                  <a href={item.href} style={{ color: '#1d4ed8', fontWeight: 600 }}>{item.title}</a>
                )}
                : {item.detail}
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="sources" style={{ marginTop: '2.5rem' }}>
          <h2 id="sources" style={{ fontSize: '1.15rem' }}>All sources</h2>
          <ol style={{ paddingLeft: '1.6rem', fontSize: '0.85rem', color: '#475569', lineHeight: 1.7 }}>
            {Object.entries(safety.sources).map(([id, source]) => (
              <li key={id}>
                <a href={source.url} target="_blank" rel="noopener noreferrer" style={{ color: '#2563eb' }}>{source.title}</a>
                {' '}(read {source.accessed})
              </li>
            ))}
          </ol>
        </section>
      </main>
    </>
  );
}
