import Head from 'next/head';
import Link from 'next/link';
import MermaidDiagram from '../components/MermaidDiagram';

// Deliberately describes service roles, not deployed resource names, endpoints
// or identifiers. See the note rendered at the foot of the page.

const REQUEST_FLOW = `%%{init: {"flowchart": {"rankSpacing": 26, "nodeSpacing": 22, "padding": 10}}}%%
flowchart TD
  START["Browser sends the problem"] --> RET["Evaluator API retrieves<br/>algorithm matches"]
  RET --> ROUTER["Deterministic router<br/>applies filters and decides"]
  ROUTER --> FIRST["Send verdict and platform<br/>to the browser"]
  FIRST --> CTX["Build model context with<br/>similar problems"]
  CTX --> LLM["Model explains the decision<br/>and assesses hardware"]
  LLM --> MERGE["Record any dissent<br/>Keep the original verdict"]
  MERGE --> COST["Estimate reference costs"]
  COST --> CITE["Check citations"]
  CITE -->|"No code"| FINAL["Send full assessment<br/>to the browser"]
  CITE -->|"Code requested"| GEN["Generate quantum code<br/>or infrastructure"]
  GEN --> ARCH["Add diagram and pricing<br/>if confidence is high enough"]
  ARCH --> FINAL

  style ROUTER fill:#1e3a8a,stroke:#60a5fa,color:#fff
  style FIRST fill:#075985,stroke:#7dd3fc,color:#fff,stroke-width:2px
  style LLM fill:#4c1d95,stroke:#a78bfa,color:#fff
  style FINAL fill:#14532d,stroke:#4ade80,color:#fff,stroke-width:2px`;

const TRUST_BOUNDARY = `flowchart LR
  subgraph PUB["Public"]
    B["Browser"]
  end
  subgraph PLAT["Managed platform, identity-bound"]
    A["Evaluator API"]
    S[("Search index")]
    M["Model endpoints"]
  end
  B -->|"anonymous, read-only<br/>no write path to the index"| A
  A -->|"managed identity"| S
  A -->|"managed identity"| M

  style PUB fill:#fef3c7,stroke:#d97706
  style PLAT fill:#eff6ff,stroke:#2563eb`;

const LAYERS = [
  {
    name: 'Retrieve evidence',
    role: 'The API combines keyword search over algorithm summaries with vector search over the full entries.',
    note: 'If hybrid search fails, the API can fall back to keywords or the local algorithm catalog.',
    colour: '#0369a1',
    bg: '#f0f9ff',
    border: '#bae6fd',
  },
  {
    name: 'Decide and send the verdict',
    role: 'The deterministic router uses the problem text and retrieved evidence. The browser can show its decision, confidence and reason before the model answers.',
    note: 'This is a platform recommendation, not evidence of a measured quantum advantage.',
    colour: '#1d4ed8',
    bg: '#eff6ff',
    border: '#bfdbfe',
  },
  {
    name: 'What the router checks',
    role: 'The six Troyer filters cover speedup, data movement, error correction, whether the problem is naturally quantum, crossover and guiding-state preparation.',
    note: 'For a curated structural speedup, only the naturally quantum requirement can be waived.',
    colour: '#a16207',
    bg: '#fefce8',
    border: '#fde68a',
  },
  {
    name: 'Explain the decision',
    role: 'The selected model receives the decision and context. It writes the explanation, proposes references and assesses the DiVincenzo hardware criteria.',
    note: 'The API records disagreements as dissent. Neither dissent nor the hardware assessment changes the verdict.',
    colour: '#6d28d9',
    bg: '#f5f3ff',
    border: '#ddd6fe',
  },
  {
    name: 'Compare costs, then check citations',
    role: 'Reference costs use provider formulas and cached compute prices by region and VM size, with fallback rates when needed.',
    note: 'The API removes references that return HTTP 404 or 410. A blocked or unreachable source is not proof that it is missing.',
    colour: '#b45309',
    bg: '#fff7ed',
    border: '#fed7aa',
  },
  {
    name: 'Generate code only when requested',
    role: 'For quantum workloads the API compiles Q# and compares hardware profiles on one execution trace. For HPC or AI/ML it generates and validates a Bicep template.',
    note: 'When confidence allows, the API adds a solution diagram and pricing. The final response includes the assessment and request trace.',
    colour: '#0f766e',
    bg: '#f0fdfa',
    border: '#99f6e4',
  },
];

export default function Architecture() {
  return (
    <>
      <Head>
        <title>Architecture | Quantum Grand Challenges</title>
        <meta name="description" content="How the Quantum Advantage Evaluator is put together: retrieval, a deterministic router, utility-scale filters, and a language model that explains rather than decides." />
      </Head>

      <main style={{ maxWidth: '1100px', margin: '0 auto', padding: 'clamp(1rem, 4vw, 2rem)', fontFamily: 'system-ui, -apple-system, sans-serif' }}>
        <Link href="/" style={{ color: '#0070f3', textDecoration: 'none', fontSize: '0.9rem' }}>
          &larr; Back to Dashboard
        </Link>

        <h1 style={{ fontSize: '2.5rem', marginTop: '1rem', marginBottom: '0.5rem' }}>Architecture</h1>
        <p style={{ color: '#666', fontSize: '1.1rem', marginBottom: '2rem', maxWidth: '70ch' }}>
          Retrieval gathers evidence, deterministic code decides, and the language model explains.
        </p>

        <section style={{ padding: '1.25rem 1.5rem', background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: '10px', marginBottom: '2rem' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.15rem', color: '#1e3a8a' }}>One request, two updates</h2>
          <p style={{ margin: 0, color: '#1e40af', fontSize: '0.95rem', lineHeight: 1.6 }}>
            The website asks for the verdict first. The same response then delivers the full assessment,
            including references and any requested code. The model cannot overrule the router.
            Clients that do not request streaming receive only the complete result.
          </p>
        </section>

        <section style={{ marginBottom: '2.5rem' }}>
          <h2 style={{ fontSize: '1.4rem' }}>Request flow</h2>
          <p style={{ color: '#64748b', fontSize: '0.95rem', margin: '0.25rem 0 1rem' }}>
            Follow one evaluation from the browser to the API and back. The last branch depends on the code generation option.
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 390px), 1fr))', gap: '1rem' }}>
            <div role="img" aria-label="After retrieval, the router sends the verdict. The model explains it, and the API records dissent, estimates costs and checks citations. If code is requested, the API generates it and adds a solution diagram and pricing when confidence allows. Then it sends the full assessment."
              style={{ background: '#0f172a', borderRadius: '10px', padding: '1rem', display: 'grid', alignItems: 'center', minWidth: 0 }}>
              <MermaidDiagram chart={REQUEST_FLOW} />
            </div>
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              {LAYERS.map((l) => (
                <div key={l.name} style={{ padding: '1rem 1.25rem', background: l.bg, border: `1px solid ${l.border}`, borderRadius: '10px' }}>
                  <h3 style={{ margin: '0 0 0.4rem', fontSize: '1.05rem', color: l.colour }}>{l.name}</h3>
                  <p style={{ margin: '0 0 0.4rem', fontSize: '0.9rem', color: '#334155', lineHeight: 1.5 }}>{l.role}</p>
                  <p style={{ margin: 0, fontSize: '0.85rem', color: '#475569', lineHeight: 1.5 }}>{l.note}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section style={{ marginBottom: '2.5rem' }}>
          <h2 style={{ fontSize: '1.4rem' }}>Trust boundary</h2>
          <p style={{ color: '#64748b', fontSize: '0.95rem', margin: '0.25rem 0 1rem', maxWidth: '70ch' }}>
            The browser can ask questions. It cannot write to the knowledge index. Everything behind the
            API authenticates with a managed identity rather than a key, and there is no ingestion path
            reachable from the public web. That matters because the index is what the router reasons over:
            anyone who could add documents to it could change the verdicts.
          </p>
          <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '10px', padding: '1.25rem' }}>
            <MermaidDiagram chart={TRUST_BOUNDARY} theme="default" />
          </div>
        </section>

        <section style={{ marginBottom: '2.5rem' }}>
          <h2 style={{ fontSize: '1.4rem' }}>Operational shape</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem', marginTop: '1rem' }}>
            {[
              { k: 'Front end', v: 'Static export, served from a CDN. No server-side rendering, no secrets in the bundle.' },
              { k: 'API', v: 'Single container, kept warm so the first request of the day is not the slow one.' },
              { k: 'Response time', v: 'Retrieval happens before the verdict. Model generation and reference checks take place after it.' },
              { k: 'Monitoring', v: 'A scheduled probe runs a real evaluation and checks the verdict, then opens and closes an issue automatically.' },
            ].map((o) => (
              <div key={o.k} style={{ padding: '1rem 1.15rem', background: 'white', border: '1px solid #e2e8f0', borderRadius: '10px' }}>
                <div style={{ fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.05em', color: '#64748b' }}>{o.k}</div>
                <div style={{ fontSize: '0.88rem', color: '#334155', marginTop: '0.35rem', lineHeight: 1.5 }}>{o.v}</div>
              </div>
            ))}
          </div>
        </section>

        <section style={{ padding: '1.25rem 1.5rem', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '10px' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.05rem', color: '#334155' }}>A note on what is shown here</h2>
          <p style={{ margin: 0, color: '#64748b', fontSize: '0.88rem', lineHeight: 1.6, maxWidth: '75ch' }}>
            This page names service roles, not deployed resources. Instance names, hostnames, deployment
            names, index names, subscription and tenant identifiers are all left out on purpose. Knowing
            the shape of the system should not tell you where to knock.
          </p>
        </section>

        <div style={{ marginTop: '2.5rem', display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
          <Link href="/evaluate/" style={{ padding: '0.7rem 1.5rem', background: '#667eea', color: 'white', borderRadius: '8px', textDecoration: 'none', fontWeight: 600 }}>
            Try the evaluator &rarr;
          </Link>
          <Link href="/costs/" style={{ padding: '0.7rem 1.5rem', background: '#f1f5f9', color: '#334155', borderRadius: '8px', textDecoration: 'none', fontWeight: 600, border: '1px solid #e2e8f0' }}>
            How costs are modelled
          </Link>
        </div>
      </main>
    </>
  );
}
