import { useState, useEffect, useRef, useCallback } from 'react';
import Head from 'next/head';
import Link from 'next/link';
import MermaidDiagram from '../components/MermaidDiagram';
import { LAST_COST_KEY } from './costs';
import { event, tag, tagEvaluation } from '../lib/clarity';
import {
  EVALUATE_TIMEOUT_MS,
  EvaluatorRequestError,
  GENERATE_TIMEOUT_MS,
  requestEvaluation,
  type EvaluationResponse,
  type RoutingDecision,
} from '../lib/evaluatorRequest';

const getVoiceErrorMessage = (error: VoiceRecognitionError) => {
  switch (error) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone access was denied. Allow microphone access or type your problem.';
    case 'no-speech':
      return 'No speech was detected. Try again or type your problem.';
    default:
      return 'Speech recognition failed. Try again or type your problem.';
  }
};

interface EvaluationResult extends EvaluationResponse {
  workspace_guidance?: {
    platform?: string;
    setup_steps?: string[];
    recommended_resources?: string;
  };
  divincenzo_assessment?: {
    scalable_qubits?: string;
    initialization?: string;
    coherence?: string;
    universal_gates?: string;
    measurement?: string;
    summary?: string;
  };
  ai_alternative?: string;
  error_correction_codes?: string[];
  model_used?: string;
  tokens_used?: number;
  // Every step the API took to produce this, with what each one decided.
  // operation_id is the Application Insights operation_Id for the same request.
  trace?: {
    trace_id?: string;
    operation_id?: string;
    total_ms?: number;
    spans?: Array<{
      name: string;
      start_ms: number;
      duration_ms: number;
      depth?: number;
      status?: string;
      attributes?: Record<string, unknown>;
    }>;
  };
  // Set by the client, not the API. Without it an empty qsharp_code cannot be told apart
  // from a request that never asked for code, and a broken generator renders as nothing.
  code_requested?: boolean;
  // Set by the client on the DEMO_MODE card: why no evaluation came back.
  failure_kind?: string;
  qsharp_code?: string;
  estimation?: Record<string, unknown>;
  resource_estimate_pareto?: Array<{
    config?: string;
    qubit_tech?: string;
    qubit_label?: string;
    qec_scheme?: string;
    family?: string;
    physical_qubits?: number | null;
    runtime_ns?: number | null;
    logical_qubits?: number | null;
    logical_depth?: number | null;
    t_count?: number | null;
    t_factory_fraction?: number | null;
    code_distance?: number | null;
    error?: string;
  }>;
  cost_analysis?: {
    status?: string;
    troyer_part_6?: string;
    recommended_quantum_target?: string;
    quantum_estimate?: {
      platform?: string;
      provider?: string;
      estimated_cost_usd?: number | null;
      shots?: number;
      feasible_today?: boolean;
      feasibility_note?: string;
      notes?: string;
    };
    ai_ml_estimate?: {
      platform?: string;
      provider?: string;
      sku?: string;
      instance_size?: string;
      estimated_cost_usd?: number | null;
      compute_hours?: number;
      usd_per_hour?: number;
      family?: string;
      source?: string;
      notes?: string;
    };
    hpc_estimate?: {
      platform?: string;
      sku?: string;
      estimated_cost_usd?: number | null;
      compute_hours?: number;
      usd_per_hour?: number;
      family?: string;
      source?: string;
      notes?: string;
    };
    comparison?: {
      ratio?: number | null;
      verdict?: string;
      quantum_cost_usd?: number;
      hpc_cost_usd?: number;
      note?: string;
    };
    feasibility?: {
      feasible_today?: boolean;
      estimated_physical_qubits?: number;
      hardware_qubits?: number;
      note?: string;
    };
    cheapest_runnable?: string | null;
    caveat?: string;
  };
  bicep_template?: string;
  bicep_validation?: {
    validated?: boolean;
    resource_count?: number;
    error?: string;
    error_summary?: string;
    skipped?: boolean;
    reason?: string;
  };
  bicep_deploy_commands?: string;
  bicep_post_deploy_note?: string;
  architecture?: {
    platform?: string;
    mermaid?: string;
    components?: string[];
    narrative?: string;
    confidence?: number;
  };
  architecture_diagram?: string;
  solution_pricing?: {
    platform?: string;
    recommended_target?: string;
    provider?: string;
    estimated_run_cost_usd?: number | null;
    shots?: number;
    basis?: string;
    feasible_today?: boolean;
    qubits_needed?: number;
    qubits_available_today?: number;
    crossover_note?: string;
    sku?: string;
    compute_hours?: number;
    status?: string;
  };
}

const EXAMPLE_PROBLEMS = [
  "Simulate the ground state energy of a 50-atom lithium cobalt oxide battery cathode material",
  "Factor a 2048-bit RSA public key to test post-quantum cryptographic resilience",
  "Optimize a vehicle routing problem with 500 delivery stops and time windows",
  "Simulate real-time quark-gluon plasma dynamics in a heavy-ion collision",
  "Train a neural network on 10 million images for medical diagnosis",
  "Model exciton transport in an organic photovoltaic thin film",
];

const FILTER_LABELS: Record<string, string> = {
  F1_proven_speedup: 'F1: Proven Speedup',
  F2_io_survives: 'F2: I/O Survives',
  F3_qec_survives: 'F3: QEC Survives',
  F4_naturally_quantum: 'F4: Naturally Quantum',
  F5_crossover_feasible: 'F5: Crossover Feasible',
  F6_state_preparation: 'F6: Guiding State Preparable',
};

const READINESS_CRITERIA = [
  ['scalable_qubits', 'Scalable qubits'],
  ['initialization', 'Initialization'],
  ['coherence', 'Coherence'],
  ['universal_gates', 'Universal gates'],
  ['measurement', 'Measurement'],
] as const;

export default function EvaluatePage() {
  const [problem, setProblem] = useState('');
  const [loading, setLoading] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isFinishing, setIsFinishing] = useState(false);
  const [voiceError, setVoiceError] = useState('');
  const [generateCode, setGenerateCode] = useState(false);
  const [earlyVerdict, setEarlyVerdict] = useState<RoutingDecision | null>(null);
  const [result, setResult] = useState<EvaluationResult | null>(null);
  const [failure, setFailure] = useState<EvaluatorRequestError | null>(null);
  const verdictPanel = useRef<HTMLDivElement>(null);
  const decision = result ?? earlyVerdict;
  const voiceRecognition = useRef<VoiceRecognition | null>(null);
  const finishTimer = useRef<number | null>(null);
  const clearFinishTimer = useCallback(() => {
    if (finishTimer.current !== null) {
      window.clearTimeout(finishTimer.current);
      finishTimer.current = null;
    }
  }, []);
  const stopVoiceRecognition = useCallback(({ abort = false }: { abort?: boolean } = {}) => {
    clearFinishTimer();
    const recognition = voiceRecognition.current;
    if (!recognition) return;
    try {
      if (abort) {
        recognition.abort();
      } else {
        recognition.stop();
      }
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      voiceRecognition.current = null;
    } catch {
      // Leave the active recognition session attached if shutdown fails.
    }
  }, [clearFinishTimer]);

  useEffect(() => {
    return () => {
      stopVoiceRecognition({ abort: true });
    };
  }, [stopVoiceRecognition]);

  // The example list can push the verdict below the fold. Don't scroll again
  // when the rest of the same answer arrives.
  useEffect(() => {
    const panel = verdictPanel.current;
    if (decision?.verdict && panel && panel.getBoundingClientRect().bottom > window.innerHeight) {
      panel.scrollIntoView({ block: 'center' });
    }
  }, [decision?.verdict]);

  // Hand the cost figures to /costs, which owns their presentation.
  useEffect(() => {
    if (!result?.cost_analysis) return;
    try {
      sessionStorage.setItem(LAST_COST_KEY, JSON.stringify({
        problem: problem.trim(),
        verdict: result.verdict,
        cost_analysis: result.cost_analysis,
        at: new Date().toISOString(),
      }));
    } catch {
      // Storage being unavailable only costs the deep link, not the evaluation.
    }
    // Intentionally keyed on the result alone: the problem text is a snapshot of
    // what produced it, and should not re-write the store as the user retypes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result]);

  const handleEvaluate = async () => {
    // Only after a voice session has ended, so the final transcript is what gets evaluated.
    if (loading || !problem.trim() || voiceRecognition.current) return;
    setLoading(true);
    setEarlyVerdict(null);
    setResult(null);
    setFailure(null);
    setVoiceError('');

    let receivedVerdict = false;
    const showVerdict = (decision: RoutingDecision) => {
      receivedVerdict = true;
      setEarlyVerdict(decision);
    };
    try {
      // Live API backend on Azure Container Apps
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'https://qgc-eval-api.jollysea-98a0f8cb.eastus.azurecontainerapps.io';
      const data = await requestEvaluation(
        `${apiBase}/api/evaluate`,
        { problem: problem.trim(), generate_code: generateCode },
        generateCode ? GENERATE_TIMEOUT_MS : EVALUATE_TIMEOUT_MS,
        fetch,
        typeof ReadableStream !== 'undefined' && typeof TextDecoder !== 'undefined' ? showVerdict : undefined,
      );
      const evaluated: EvaluationResult = { ...data, code_requested: generateCode };
      setResult(evaluated);
      setEarlyVerdict(null);
      // Carries trace.operation_id into the session recording, so a replay can
      // be resolved to the backend trace behind it. See website/lib/clarity.ts.
      tagEvaluation(evaluated);
    } catch (err) {
      const failed = err instanceof EvaluatorRequestError
        ? err
        : new EvaluatorRequestError('invalid_response', 'The evaluator result could not be displayed.');
      setFailure(failed);
      if (receivedVerdict) {
        tag('qgc_failure_kind', failed.kind);
        event('qgc_evaluation_incomplete');
        return;
      }
      // Not an evaluation: a placeholder that says why there is none.
      const demo: EvaluationResult = {
        verdict: 'DEMO_MODE',
        confidence: 0,
        advantage_class: 'unknown',
        recommended_algorithm: 'N/A',
        troyer_filters: {},
        red_flags: [`No evaluation was produced. ${failed.message}`],
        hpc_alternative: 'Run `python agents/orchestrator/evaluate.py "your problem"` locally to get a real evaluation',
        explanation: 'The live evaluator runs on Azure Container Apps and calls the Azure AI Foundry model router and the knowledge base in Azure AI Search. This request did not complete, so nothing on this card evaluates your problem. Try again, or run the evaluator locally.',
        similar_problems: [],
        references: [],
        failure_kind: failed.kind,
      };
      setResult(demo);
      // Tagged so DEMO MODE is countable. The uptime probe checks the API; it
      // has never checked what a visitor's browser actually rendered.
      tagEvaluation(demo);
    } finally {
      setLoading(false);
    }
  };

  const handleVoiceInput = () => {
    if (typeof window === 'undefined') return;

    const activeRecognition = voiceRecognition.current;
    if (activeRecognition) {
      // The final transcript can arrive after stop(). The session stays open, and the text
      // read-only, until the recogniser ends, so the transcript cannot overwrite anything.
      const release = () => {
        clearFinishTimer();
        activeRecognition.onresult = null;
        activeRecognition.onerror = null;
        activeRecognition.onend = null;
        if (voiceRecognition.current === activeRecognition) {
          voiceRecognition.current = null;
        }
        setIsListening(false);
        setIsFinishing(false);
      };
      setIsFinishing(true);
      // A recogniser that never reports its end must not leave the text locked. Abort it, so it
      // cannot deliver a transcript later, and say so, so the user checks the text or retries.
      finishTimer.current = window.setTimeout(() => {
        try {
          activeRecognition.abort();
        } catch {
          // Released below either way.
        }
        release();
        setVoiceError('The transcript did not arrive in time. Check the text, or speak again.');
      }, 5000);
      try {
        activeRecognition.stop();
      } catch {
        try {
          activeRecognition.abort();
        } catch {
          release();
        }
      }
      return;
    }

    setVoiceError('');
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setVoiceError('Voice input is not supported by this browser. You can still type your problem.');
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = 'en-US';
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .filter((voiceResult) => voiceResult.isFinal)
        .map((voiceResult) => voiceResult[0].transcript)
        .join(' ')
        .trim();
      if (transcript) setProblem(transcript);
    };
    recognition.onerror = (event) => {
      if (event.error === 'aborted') return;
      setVoiceError(getVoiceErrorMessage(event.error));
    };
    recognition.onend = () => {
      clearFinishTimer();
      voiceRecognition.current = null;
      setIsListening(false);
      setIsFinishing(false);
    };
    voiceRecognition.current = recognition;
    setIsListening(true);
    try {
      recognition.start();
    } catch {
      voiceRecognition.current = null;
      setIsListening(false);
      setVoiceError('Speech recognition could not start. Try again or type your problem.');
    }
  };

  const verdictColor = (v: string) => {
    if (v === 'QUANTUM_ADVANTAGE') return { bg: '#dcfce7', fg: '#166534', icon: '✅' };
    if (v === 'HPC_PREFERRED') return { bg: '#dbeafe', fg: '#1e40af', icon: '💻' };
    if (v === 'AI_ML_PREFERRED') return { bg: '#f3e8ff', fg: '#6b21a8', icon: '🤖' };
    if (v === 'INCONCLUSIVE') return { bg: '#fef3c7', fg: '#92400e', icon: '🔍' };
    return { bg: '#f3f4f6', fg: '#374151', icon: '❓' };
  };

  const vc = decision ? verdictColor(decision.verdict) : null;
  const readiness = result?.divincenzo_assessment;
  const criteria = READINESS_CRITERIA.filter(([key]) => ['met', 'partial', 'not_yet'].includes(readiness?.[key] ?? ''));

  // How the generated Q# came out. quantum_work is false for a program that compiled but uses
  // too few qubits to run the algorithm - a classical placeholder - which is never shown as
  // code: two of three production Shor requests returned trial division, estimated at 17 qubits.
  const codegen = (result?.estimation || {}) as {
    compiled?: boolean;
    quantum_work?: boolean | null;
    error?: string;
    estimate_error?: string;
    attempt_count?: number;
  };
  const codeUsable = !!result?.qsharp_code && codegen.compiled !== false && codegen.quantum_work !== false;
  const bicep = result?.bicep_validation;
  const bicepError = bicep?.error_summary || bicep?.error;
  const resourceCount = bicep?.resource_count ?? 0;
  const bicepValidated = bicep?.validated === true && !bicep.skipped && !bicepError &&
    Number.isInteger(resourceCount) && resourceCount > 0;

  return (
    <>
      <Head>
        <title>Evaluate Your Problem  Quantum Grand Challenges</title>
        <meta name="description" content="AI-powered quantum advantage evaluation" />
      </Head>
      <main style={{ maxWidth: '900px', margin: '0 auto', padding: '2rem', fontFamily: 'system-ui, -apple-system, sans-serif' }}>
        <style dangerouslySetInnerHTML={{ __html: '@keyframes qspin-rot{from{transform:rotate(0)}to{transform:rotate(360deg)}}' }} />
        <Link href="/" style={{ color: '#0070f3', textDecoration: 'none', fontSize: '0.9rem' }}>
          &larr; Back to Dashboard
        </Link>

        <h1 style={{ fontSize: '2.5rem', marginTop: '1rem', marginBottom: '0.5rem' }}>
          Quantum Advantage Evaluator
        </h1>
        <p style={{ color: '#666', fontSize: '1.1rem', marginBottom: '0.75rem' }}>
          Describe your problem to compare quantum computing, AI/ML and Azure HPC. The router recommends a platform first. The model then explains the decision and assesses hardware readiness.
        </p>
        <p style={{ color: '#64748b', fontSize: '0.9rem', marginBottom: '2rem' }}>
          See what it has already answered in the{' '}
          <Link href="/library/" style={{ color: '#0070f3', textDecoration: 'none', fontWeight: 600 }}>solution library</Link>.
        </p>

        {/* Input */}
        <div style={{ marginBottom: '1.5rem' }}>
          <textarea
            value={problem}
            onChange={(e) => setProblem(e.target.value)}
            aria-label="Problem description"
            readOnly={isListening || loading}
            aria-busy={isListening}
            placeholder="Describe your quantum computing problem..."
            rows={4}
            style={{
              width: '100%', boxSizing: 'border-box', padding: '1rem', fontSize: '1rem', borderRadius: '10px',
              border: '2px solid #e5e7eb', fontFamily: 'inherit', resize: 'vertical',
              outline: 'none', transition: 'border-color 0.2s',
            }}
            onFocus={(e) => { e.currentTarget.style.borderColor = '#667eea'; }}
            onBlur={(e) => { e.currentTarget.style.borderColor = '#e5e7eb'; }}
          />
          <p style={{ color: '#6b7280', fontSize: '0.85rem', margin: '0.5rem 0' }}>
            Voice recognition may send audio to your browser&apos;s speech service. Only the editable transcript is sent to the evaluator.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '1rem', marginTop: '0.75rem' }}>
            <button
              onClick={handleEvaluate}
              disabled={loading || isListening || !problem.trim()}
              style={{
                padding: '0.75rem 2rem', fontSize: '1rem',
                background: loading ? '#9ca3af' : '#667eea', color: 'white',
                border: 'none', borderRadius: '8px', cursor: loading ? 'wait' : 'pointer',
                fontWeight: 600,
              }}
            >
              {loading ? (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem' }}>
                  <span style={{ display: 'inline-block', animation: 'qspin-rot 1s linear infinite' }}>⚛️</span>
                  Evaluating...
                </span>
              ) : 'Evaluate Problem'}
            </button>
            <button
              type="button"
              onClick={handleVoiceInput}
              disabled={loading || isFinishing}
              aria-pressed={isListening}
              aria-label={isFinishing ? 'Finishing transcript' : isListening ? 'Stop listening' : 'Speak problem'}
              style={{
                padding: '0.75rem 1rem', fontSize: '1rem',
                background: isFinishing ? '#e5e7eb' : isListening ? '#dc2626' : '#f3f4f6',
                color: isListening && !isFinishing ? 'white' : '#374151',
                border: '1px solid #d1d5db', borderRadius: '8px', cursor: loading || isFinishing ? 'not-allowed' : 'pointer',
                fontWeight: 600,
              }}
            >
              {isFinishing ? (
                'Finishing...'
              ) : isListening ? (
                <><span aria-hidden="true">■</span> Stop listening</>
              ) : (
                <><span aria-hidden="true">🎙️</span> Speak problem</>
              )}
            </button>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.9rem', color: '#374151', cursor: 'pointer' }}>
              <input type="checkbox" checked={generateCode} disabled={loading} onChange={(e) => setGenerateCode(e.target.checked)} />
              Generate code (Q# for Quantum, Bicep for HPC/AI)
            </label>
          </div>
          {isListening && (
            <p role="status" style={{ color: '#b91c1c', fontSize: '0.9rem' }}>
              {isFinishing
                ? 'Finishing the transcript...'
                : 'Listening... Speak your problem, then stop listening to review the transcript.'}
            </p>
          )}
          {voiceError && <p role="alert" style={{ color: '#b91c1c', fontSize: '0.9rem' }}>{voiceError}</p>}
        </div>

        {/* Example problems */}
        <div style={{ marginBottom: '2rem' }}>
          <div style={{ fontSize: '0.85rem', color: '#6b7280', marginBottom: '0.5rem' }}>Try an example:</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
            {EXAMPLE_PROBLEMS.map((ex, i) => (
              <button
                key={i}
                onClick={() => setProblem(ex)}
                disabled={isListening || loading}
                style={{
                  padding: '0.4rem 0.8rem', fontSize: '0.8rem', background: '#f3f4f6',
                  border: '1px solid #e5e7eb', borderRadius: '6px', cursor: isListening ? 'not-allowed' : 'pointer',
                  color: '#374151', maxWidth: '300px', textAlign: 'left',
                }}
              >
                {ex.slice(0, 60)}...
              </button>
            ))}
          </div>
        </div>

        <div ref={verdictPanel} role="status" aria-atomic="true">
          {loading && !decision && (
            <p style={{ padding: '1.25rem', background: '#0f172a', color: '#e2e8f0', borderRadius: '12px' }}>
              Looking up relevant algorithms and evaluating your problem...
            </p>
          )}
          {decision && vc && (
            <div style={{
              padding: '1.5rem', borderRadius: '12px', background: vc.bg, color: vc.fg,
              border: `2px solid ${vc.fg}22`, marginBottom: '1.5rem',
            }}>
              <h2 style={{ margin: '0 0 0.5rem', fontSize: '1.5rem' }}>
                <span aria-hidden="true">{vc.icon}</span> {decision.verdict.replace(/_/g, ' ')}
              </h2>
              {decision.confidence > 0 && (
                <div>
                  Confidence: {(decision.confidence * 100).toFixed(0)}%
                  {result && <> | Algorithm: {result.recommended_algorithm} | Class: {result.advantage_class}</>}
                </div>
              )}
              {decision.recommended_platform && (
                <div style={{ marginTop: '0.75rem', fontSize: '0.95rem', lineHeight: 1.5 }}>
                  <strong>Recommended platform: {decision.recommended_platform.replace(/_/g, ' ')}.</strong>{' '}
                  {decision.platform_reason}
                </div>
              )}
              {decision.verdict === 'QUANTUM_ADVANTAGE' && (
                <p style={{ margin: '0.5rem 0 0' }}>This is a routing recommendation, not a measured advantage on current hardware.</p>
              )}
              {earlyVerdict && loading && (
                <p style={{ margin: '1rem 0 0', borderTop: `1px solid ${vc.fg}44`, paddingTop: '0.75rem' }}>
                  <strong>Verdict ready.</strong> Preparing the explanation and checking references.
                  {generateCode && ' Code generation was also requested.'}
                </p>
              )}
            </div>
          )}
        </div>
        {failure && (
          <div role="alert" style={{
            marginBottom: '1.5rem', padding: '1rem 1.25rem', background: '#fef2f2',
            border: '2px solid #dc2626', borderRadius: '10px', color: '#7f1d1d', lineHeight: 1.5,
          }}>
            {earlyVerdict ? (
              <><strong>Only the routing decision is available.</strong> {failure.message} Try again for the full assessment.</>
            ) : (
              <><strong>The live evaluator did not return a result.</strong> {failure.message} Nothing below is an evaluation of your problem.</>
            )}
          </div>
        )}
        {result && (
          <div>

            {/* Troyer Filters */}
            {Object.keys(result.troyer_filters).length > 0 && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#f8fafc', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                <h3 style={{ marginTop: 0, color: '#0f172a' }}>Troyer Utility-Scale Filters</h3>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.75rem' }}>
                  {Object.entries(result.troyer_filters).map(([key, val]) => (
                    <div key={key} style={{
                      padding: '0.75rem', borderRadius: '8px',
                      background: val ? '#dcfce7' : '#fef2f2',
                      border: `1px solid ${val ? '#bbf7d0' : '#fecaca'}`,
                    }}>
                      <span style={{ marginRight: '0.5rem' }}>{val ? '✅' : '❌'}</span>
                      <span style={{ fontSize: '0.85rem', color: val ? '#166534' : '#991b1b' }}>
                        {FILTER_LABELS[key] || key}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Workspace Guidance */}
            {result.workspace_guidance && result.workspace_guidance.platform && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#f0fdf4', borderRadius: '10px', border: '1px solid #bbf7d0' }}>
                <h3 style={{ marginTop: 0, color: '#166534' }}>🔧 Azure Workspace Setup</h3>
                <div style={{ fontSize: '0.95rem', fontWeight: 600, color: '#166534', marginBottom: '0.5rem' }}>
                  {result.workspace_guidance.platform}
                </div>
                {result.workspace_guidance.setup_steps && result.workspace_guidance.setup_steps.length > 0 && (
                  <ol style={{ margin: '0.5rem 0 0', paddingLeft: '1.2rem', color: '#374151', lineHeight: 1.8 }}>
                    {result.workspace_guidance.setup_steps.map((step, i) => <li key={i}>{step}</li>)}
                  </ol>
                )}
                {result.workspace_guidance.recommended_resources && (
                  <p style={{ margin: '0.5rem 0 0', color: '#6b7280', fontSize: '0.9rem' }}>
                    <strong>Resources:</strong> {result.workspace_guidance.recommended_resources}
                  </p>
                )}
              </div>
            )}

            {/* DiVincenzo Assessment */}
            {readiness && (readiness.summary || criteria.length > 0) && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#fefce8', borderRadius: '10px', border: '1px solid #fde68a' }}>
                <h3 style={{ margin: '0 0 0.35rem', color: '#92400e' }}>DiVincenzo Hardware Readiness</h3>
                <p style={{ margin: '0 0 0.75rem', color: '#854d0e', fontSize: '0.88rem' }}>
                  Model assessment, not a hardware measurement. It does not change the verdict.
                </p>
                {readiness.summary && <p style={{ margin: '0 0 0.75rem', color: '#78350f', lineHeight: 1.5 }}>{readiness.summary}</p>}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '0.5rem' }}>
                  {criteria.map(([key, label]) => {
                    const val = readiness[key];
                    const bg = val === 'met' ? '#dcfce7' : val === 'partial' ? '#fef3c7' : '#fef2f2';
                    return (
                      <div key={key} style={{ padding: '0.65rem', borderRadius: '6px', background: bg, color: '#1e293b', fontSize: '0.88rem' }}>
                        {label}
                        <strong style={{ display: 'block', marginTop: '0.25rem' }}>{val === 'met' ? 'Met' : val === 'partial' ? 'Partial' : 'Not yet'}</strong>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Error Correction Codes */}
            {result.error_correction_codes && result.error_correction_codes.length > 0 && (
              <div style={{ marginBottom: '1.5rem', padding: '1rem', background: '#f8fafc', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
                <strong>QEC Codes:</strong>{' '}
                {result.error_correction_codes.map((code, i) => (
                  <a key={i} href={`https://errorcorrectionzoo.org/c/${code}`} target="_blank" rel="noopener noreferrer"
                    style={{ display: 'inline-block', margin: '0.2rem', padding: '0.2rem 0.6rem', background: '#dbeafe', borderRadius: '4px', fontSize: '0.85rem', color: '#1e40af', textDecoration: 'none' }}>
                    {code}
                  </a>
                ))}
              </div>
            )}
            {/* Red Flags */}
            {result.red_flags.length > 0 && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#fef2f2', borderRadius: '10px', border: '1px solid #fecaca' }}>
                <h3 style={{ marginTop: 0, color: '#991b1b' }}>Red Flags</h3>
                <ul style={{ margin: 0, paddingLeft: '1.2rem', color: '#7f1d1d', lineHeight: 1.6 }}>
                  {result.red_flags.map((flag, i) => <li key={i}>{flag}</li>)}
                </ul>
              </div>
            )}

            {/* AI/ML Alternative */}
            {result.ai_alternative && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#faf5ff', borderRadius: '10px', border: '1px solid #e9d5ff' }}>
                <h3 style={{ marginTop: 0, color: '#6b21a8' }}>🤖 AI/ML Alternative</h3>
                <p style={{ margin: 0, color: '#581c87', lineHeight: 1.6 }}>{result.ai_alternative}</p>
              </div>
            )}

            {/* HPC Alternative */}
            {result.hpc_alternative && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#eff6ff', borderRadius: '10px', border: '1px solid #bfdbfe' }}>
                <h3 style={{ marginTop: 0, color: '#1e40af' }}>💻 Azure HPC Alternative</h3>
                <p style={{ margin: 0, color: '#1e3a5f', lineHeight: 1.6 }}>{result.hpc_alternative}</p>
              </div>
            )}

            {/* Explanation */}
            {result.explanation && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#fafafa', borderRadius: '10px', border: '1px solid #e5e7eb' }}>
                <h3 style={{ marginTop: 0 }}>Detailed Assessment</h3>
                <p style={{ margin: 0, color: '#374151', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{result.explanation}</p>
              </div>
            )}

            {/* Q# Code. Gated on the compile result: showing source that does not build,
                under a heading that says "Generated Q# Code", presents a failure as a
                deliverable. The panel below reports it instead. */}
            {codeUsable && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#1e1e2e', borderRadius: '10px', border: '1px solid #313244' }}>
                <h3 style={{ marginTop: 0, color: '#cdd6f4' }}>Generated Q# Code</h3>
                <pre style={{ margin: 0, color: '#a6e3a1', fontSize: '0.85rem', overflow: 'auto', maxHeight: '400px', lineHeight: 1.5 }}>
                  {result.qsharp_code}
                </pre>
                {result.estimation && typeof result.estimation.physical_qubits === 'number' && (
                  <div style={{ marginTop: '0.75rem', padding: '0.75rem 1rem', background: '#313244', borderRadius: '6px', color: '#cdd6f4', fontSize: '0.85rem' }}>
                    <strong style={{ color: '#89b4fa' }}>Default Resource Estimate</strong>
                    <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '0.25rem 1rem', margin: '0.5rem 0 0' }}>
                      {typeof result.estimation.physical_qubits === 'number' && (
                        <>
                          <dt style={{ color: '#94a3b8' }}>Physical qubits</dt>
                          <dd style={{ margin: 0, color: '#a6e3a1' }}>{result.estimation.physical_qubits.toLocaleString()}</dd>
                        </>
                      )}
                      {typeof result.estimation.runtime_ns === 'number' && (
                        <>
                          <dt style={{ color: '#94a3b8' }}>Runtime</dt>
                          <dd style={{ margin: 0, color: '#a6e3a1' }}>
                            {(result.estimation.runtime_ns / 1e6).toFixed(2)} ms
                            {' '}({result.estimation.runtime_ns.toLocaleString()} ns)
                          </dd>
                        </>
                      )}
                      {typeof result.estimation.logical_depth === 'number' && (
                        <>
                          <dt style={{ color: '#94a3b8' }}>Logical depth</dt>
                          <dd style={{ margin: 0, color: '#a6e3a1' }}>{result.estimation.logical_depth.toLocaleString()}</dd>
                        </>
                      )}
                    </dl>
                  </div>
                )}
                {typeof codegen.estimate_error === 'string' && (
                  <div style={{ marginTop: '0.75rem', padding: '0.5rem 0.8rem', background: '#7f1d1d', borderRadius: '6px', color: '#fca5a5', fontSize: '0.85rem' }}>
                    The program compiled, but resource estimation failed: {codegen.estimate_error.slice(0, 250)}
                  </div>
                )}
              </div>
            )}

            {/* Pareto resource sweep  quantum tech × QEC scheme comparison */}
            {result.resource_estimate_pareto && result.resource_estimate_pareto.length > 0 && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#0b1220', borderRadius: '10px', border: '1px solid #1e293b' }}>
                <h3 style={{ marginTop: 0, color: '#e2e8f0' }}>Resource Estimate · Pareto Sweep</h3>
                <p style={{ color: '#94a3b8', fontSize: '0.85rem', margin: '0 0 0.75rem' }}>
                  The same program estimated on {result.resource_estimate_pareto.length} hardware
                  profiles, each with a surface code. They differ in gate time (nanoseconds or
                  microseconds) and physical error rate (10⁻³ or 10⁻⁴).
                </p>
                <div style={{ overflow: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem', color: '#cbd5e1' }}>
                    <thead>
                      <tr style={{ background: '#1e293b', textAlign: 'left' }}>
                        <th style={{ padding: '0.5rem 0.75rem' }}>Qubit technology</th>
                        <th style={{ padding: '0.5rem 0.75rem' }}>QEC</th>
                        <th style={{ padding: '0.5rem 0.75rem', textAlign: 'right' }}>Physical qubits</th>
                        <th style={{ padding: '0.5rem 0.75rem', textAlign: 'right' }}>Runtime (ms)</th>
                        <th style={{ padding: '0.5rem 0.75rem', textAlign: 'right' }}>T-factory %</th>
                        <th style={{ padding: '0.5rem 0.75rem', textAlign: 'right' }}>Logical depth</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.resource_estimate_pareto.map((row, i) => (
                        <tr key={i} style={{ borderTop: '1px solid #1e293b' }}>
                          <td style={{ padding: '0.5rem 0.75rem' }}>{row.qubit_label || row.qubit_tech || ''}</td>
                          <td style={{ padding: '0.5rem 0.75rem' }}>{row.qec_scheme || ''}</td>
                          {row.error ? (
                            <td colSpan={4} style={{ padding: '0.5rem 0.75rem', color: '#fca5a5' }}>
                              {row.error}
                            </td>
                          ) : (
                            <>
                              <td style={{ padding: '0.5rem 0.75rem', textAlign: 'right', color: '#7dd3fc' }}>
                                {typeof row.physical_qubits === 'number' ? row.physical_qubits.toLocaleString() : ''}
                              </td>
                              <td style={{ padding: '0.5rem 0.75rem', textAlign: 'right', color: '#a6e3a1' }}>
                                {typeof row.runtime_ns === 'number' ? (row.runtime_ns / 1e6).toFixed(2) : ''}
                              </td>
                              <td style={{ padding: '0.5rem 0.75rem', textAlign: 'right', color: '#fbbf24' }}>
                                {typeof row.t_factory_fraction === 'number'
                                  ? `${(row.t_factory_fraction * 100).toFixed(1)}%`
                                  : ''}
                              </td>
                              <td style={{ padding: '0.5rem 0.75rem', textAlign: 'right' }}>
                                {typeof row.logical_depth === 'number' ? row.logical_depth.toLocaleString() : ''}
                              </td>
                            </>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Code generation was asked for and produced nothing usable: no code at all, code
                that failed to compile after every retry, or code that compiled but does no
                quantum work. */}
            {result.code_requested && !result.bicep_template && !codeUsable && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#7f1d1d', borderRadius: '10px', border: '1px solid #b91c1c' }}>
                <h3 style={{ marginTop: 0, color: '#fecaca' }}>
                  {!result.qsharp_code
                    ? 'Code generation did not return anything'
                    : codegen.compiled === false ? 'Generated Q# did not compile' : 'Generated Q# does no quantum work'}
                </h3>
                <p style={{ color: '#fca5a5', fontSize: '0.9rem', margin: '0 0 0.5rem' }}>
                  The verdict above is unaffected — it is produced by the router, not the
                  generator. Only the generated artefact is missing.
                  {codegen.quantum_work === false && (
                    <> The program compiled, but it is a classical placeholder rather than an
                    implementation of the algorithm, so neither it nor a resource estimate for it
                    is shown.</>
                  )}
                  {typeof codegen.attempt_count === 'number' && (
                    <> Made {codegen.attempt_count} attempts, each repair given the problem with
                    the previous one.</>
                  )}
                </p>
                {typeof codegen.error === 'string' && (
                  <pre style={{ margin: 0, padding: '0.6rem', background: '#450a0a', borderRadius: '6px', color: '#fecaca', fontSize: '0.8rem', whiteSpace: 'pre-wrap' }}>
                    {codegen.error}
                  </pre>
                )}
                {result.bicep_validation?.error && (
                  <pre style={{ margin: 0, padding: '0.6rem', background: '#450a0a', borderRadius: '6px', color: '#fecaca', fontSize: '0.8rem', whiteSpace: 'pre-wrap' }}>
                    {result.bicep_validation.error}
                  </pre>
                )}
              </div>
            )}


            {/* Bicep Workspace Template (HPC / AI_ML) */}
            {result.bicep_template && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#0f172a', borderRadius: '10px', border: '1px solid #1e293b' }}>
                <h3 style={{ marginTop: 0, color: '#e2e8f0' }}>
                  🏗️ Generated Azure Workspace Bicep Template
                </h3>
                {bicepValidated ? (
                  <p style={{ color: '#86efac', fontSize: '0.9rem', margin: '0 0 0.75rem' }}>
                    Bicep syntax validated. Review the resources, permissions and costs before deploying.
                  </p>
                ) : (
                  <p role="alert" style={{ color: '#fecaca', fontSize: '0.9rem', margin: '0 0 0.75rem', overflowWrap: 'anywhere' }}>
                    <strong>Draft only. Do not deploy.</strong>{' '}
                    {bicep?.skipped
                      ? `Validation skipped: ${bicep.reason || 'Bicep validation unavailable.'}`
                      : bicepError?.split('\n', 1)[0].slice(0, 400) || 'No validated workspace resources were confirmed.'}
                  </p>
                )}
                <pre style={{ margin: 0, color: '#7dd3fc', fontSize: '0.82rem', overflow: 'auto', maxHeight: '400px', lineHeight: 1.5, padding: '0.75rem', background: '#020617', borderRadius: '6px' }}>
                  {result.bicep_template}
                </pre>
                {bicepValidated && result.bicep_deploy_commands && (
                  <details style={{ marginTop: '0.75rem' }}>
                    <summary style={{ color: '#cbd5e1', cursor: 'pointer', fontSize: '0.9rem' }}>Deploy commands</summary>
                    <pre style={{ margin: '0.5rem 0 0', color: '#fbbf24', fontSize: '0.8rem', padding: '0.5rem', background: '#020617', borderRadius: '6px', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                      {result.bicep_deploy_commands}
                    </pre>
                  </details>
                )}
                {bicepValidated && result.bicep_post_deploy_note && (
                  <p style={{ marginTop: '0.5rem', color: '#94a3b8', fontSize: '0.82rem', fontStyle: 'italic', overflowWrap: 'anywhere' }}>
                    💡 {result.bicep_post_deploy_note}
                  </p>
                )}
              </div>
            )}

            {/* Final step 1: solution architecture (Mermaid), grounded in the recommendation */}
            {result.architecture_diagram && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#0f172a', borderRadius: '10px', border: '1px solid #1e293b' }}>
                <h3 style={{ marginTop: 0, color: '#e2e8f0' }}>
                  🗺️ Solution Architecture
                  {typeof result.architecture?.confidence === 'number' && (
                    <span style={{ marginLeft: '0.5rem', fontSize: '0.8rem', color: '#94a3b8' }}>
                      ({Math.round((result.architecture.confidence || 0) * 100)}% confidence)
                    </span>
                  )}
                </h3>
                {result.architecture?.narrative && (
                  <p style={{ color: '#94a3b8', fontSize: '0.85rem', margin: '0 0 0.75rem' }}>
                    {result.architecture.narrative}
                  </p>
                )}
                <div style={{ background: '#020617', borderRadius: '6px', padding: '0.75rem' }}>
                  <MermaidDiagram chart={result.architecture_diagram} />
                </div>
                {result.architecture?.components && result.architecture.components.length > 0 && (
                  <ul style={{ color: '#cbd5e1', fontSize: '0.82rem', marginTop: '0.75rem', lineHeight: 1.6 }}>
                    {result.architecture.components.map((c, i) => <li key={i}>{c}</li>)}
                  </ul>
                )}
              </div>
            )}

            {/* Cost has its own page; this is the headline and the way in. */}
            {result.cost_analysis && (result.cost_analysis.quantum_estimate || result.cost_analysis.ai_ml_estimate || result.cost_analysis.hpc_estimate) && (() => {
              const ca = result.cost_analysis;
              const label: Record<string, string> = { quantum: 'Quantum', ai_ml: 'Azure AI/ML', hpc: 'Azure HPC' };
              const cheapest = ca.cheapest_runnable;
              const cheapCost =
                cheapest === 'quantum' ? ca.quantum_estimate?.estimated_cost_usd :
                cheapest === 'ai_ml' ? ca.ai_ml_estimate?.estimated_cost_usd :
                cheapest === 'hpc' ? ca.hpc_estimate?.estimated_cost_usd : undefined;
              const fmt = (x: number | null | undefined) =>
                typeof x === 'number' ? `$${x.toLocaleString(undefined, { maximumFractionDigits: 2 })}` : 'n/a';
              return (
                <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#fff', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                  <h3 style={{ marginTop: 0, color: '#0f172a' }}>Cost</h3>
                  {ca.feasibility?.feasible_today === false && (
                    <p style={{ margin: '0 0 0.5rem', fontSize: '0.88rem', color: '#9a3412' }}>
                      ⚛️ Running this program fault-tolerantly needs about {(ca.feasibility.estimated_physical_qubits || 0).toLocaleString()} physical qubits; the device priced here{ca.quantum_estimate?.provider ? ` (${ca.quantum_estimate.provider})` : ''} has {ca.feasibility.hardware_qubits}.
                    </p>
                  )}
                  {cheapest && (
                    <p style={{ margin: '0 0 0.75rem', fontSize: '0.9rem', color: '#334155' }}>
                      <strong>Runnable today: {label[cheapest] || cheapest}</strong>
                      {typeof cheapCost === 'number' ? ` at roughly ${fmt(cheapCost)} for a reference run.` : '.'}
                    </p>
                  )}
                  <p style={{ margin: '0 0 0.85rem', fontSize: '0.82rem', color: '#64748b', fontStyle: 'italic' }}>
                    Per-unit rates across three different billing models. Cost alone does not determine advantage.
                  </p>
                  <Link href="/costs/" style={{ color: '#0070f3', textDecoration: 'none', fontWeight: 600, fontSize: '0.9rem' }}>
                    See the full per-run breakdown &rarr;
                  </Link>
                </div>
              );
            })()}

            {/* Final step 2: run-cost guesstimate for the generated solution */}
            {result.solution_pricing && typeof result.solution_pricing.estimated_run_cost_usd !== 'undefined' && (
              <div style={{ marginBottom: '1.5rem', padding: '1.25rem', background: '#0f172a', borderRadius: '10px', border: '1px solid #1e293b' }}>
                <h3 style={{ marginTop: 0, color: '#e2e8f0' }}>💰 Cost to Run This Solution</h3>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: '0.5rem', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: '1.6rem', fontWeight: 700, color: '#fbbf24' }}>
                    {result.solution_pricing.estimated_run_cost_usd === null
                      ? 'Quote only'
                      : `$${Number(result.solution_pricing.estimated_run_cost_usd).toLocaleString(undefined, { maximumFractionDigits: 2 })}`}
                  </span>
                  <span style={{ color: '#94a3b8', fontSize: '0.85rem' }}>
                    {result.solution_pricing.platform}
                    {result.solution_pricing.provider ? ` · ${result.solution_pricing.provider}` : ''}
                    {result.solution_pricing.sku ? ` · ${result.solution_pricing.sku}` : ''}
                  </span>
                </div>
                {result.solution_pricing.basis && (
                  <p style={{ color: '#94a3b8', fontSize: '0.82rem', margin: '0.5rem 0 0' }}>{result.solution_pricing.basis}</p>
                )}
                {typeof result.solution_pricing.feasible_today === 'boolean' && (
                  <div style={{ marginTop: '0.6rem', padding: '0.4rem 0.8rem', borderRadius: '6px', fontSize: '0.85rem',
                    background: result.solution_pricing.feasible_today ? '#064e3b' : '#7c2d12',
                    color: result.solution_pricing.feasible_today ? '#6ee7b7' : '#fdba74' }}>
                    {result.solution_pricing.feasible_today
                      ? '✅ Runnable on today’s hardware'
                      : `⏳ Not runnable fault-tolerantly yet: needs about ${Number(result.solution_pricing.qubits_needed || 0).toLocaleString()} physical qubits; the device priced here${result.solution_pricing.provider ? ` (${result.solution_pricing.provider})` : ''} has ${result.solution_pricing.qubits_available_today}`}
                  </div>
                )}
                {result.solution_pricing.crossover_note && (
                  <p style={{ color: '#64748b', fontSize: '0.78rem', margin: '0.5rem 0 0', fontStyle: 'italic' }}>
                    {result.solution_pricing.crossover_note}
                  </p>
                )}
              </div>
            )}

            {/* References */}
            {result.references && result.references.length > 0 && (
              <div style={{ marginBottom: '1.5rem', padding: '1rem', background: '#f8fafc', borderRadius: '8px' }}>
                <strong>References:</strong>{' '}
                {result.references.map((ref, i) => (
                  <span key={i} style={{ display: 'inline-block', margin: '0.2rem', padding: '0.2rem 0.6rem', background: '#e5e7eb', borderRadius: '4px', fontSize: '0.85rem' }}>
                    {ref}
                  </span>
                ))}
              </div>
            )}

            {/* Model info */}
            {result.model_used && (
              <div style={{ fontSize: '0.8rem', color: '#9ca3af', textAlign: 'right' }}>
                Model: {result.model_used}{result.tokens_used ? ` | ${result.tokens_used} tokens` : ''}
              </div>
            )}
          </div>
        )}

        {/* How it works */}
        <section style={{ marginTop: '3rem', padding: '2rem', background: '#f0f4ff', borderRadius: '12px' }}>
          <h2 style={{ marginTop: 0 }}>How It Works</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
            <div style={{ background: 'white', padding: '1rem', borderRadius: '8px' }}>
              <div style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>1️⃣</div>
              <strong>Classify</strong>
              <p style={{ fontSize: '0.9rem', color: '#666', margin: '0.5rem 0 0' }}>Match your problem to known quantum algorithms via hybrid AI Search</p>
            </div>
            <div style={{ background: 'white', padding: '1rem', borderRadius: '8px' }}>
              <div style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>2️⃣</div>
              <strong>Filter</strong>
              <p style={{ fontSize: '0.9rem', color: '#666', margin: '0.5rem 0 0' }}>Apply Troyer&apos;s utility-scale filters to the match and the problem description.</p>
            </div>
            <div style={{ background: 'white', padding: '1rem', borderRadius: '8px' }}>
              <div style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>3️⃣</div>
              <strong>Decide</strong>
              <p style={{ fontSize: '0.9rem', color: '#666', margin: '0.5rem 0 0' }}>The router sends its platform recommendation before the model answers.</p>
            </div>
            <div style={{ background: 'white', padding: '1rem', borderRadius: '8px' }}>
              <div style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>4️⃣</div>
              <strong>Explain and check</strong>
              <p style={{ fontSize: '0.9rem', color: '#666', margin: '0.5rem 0 0' }}>The model explains the verdict. The API records dissent, estimates costs and checks citations before optional code generation.</p>
            </div>
          </div>
        </section>

        {/* Hybrid Compute Platform  inspired by Microsoft Quantum Architecture Series */}
        <section style={{ marginTop: '2.5rem', padding: '2rem', background: 'linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%)', borderRadius: '12px', textAlign: 'center' }}>
          <p style={{ fontSize: '0.85rem', color: '#6b7280', textTransform: 'uppercase', letterSpacing: '0.1em', margin: '0 0 0.25rem' }}>
            Microsoft Quantum Architecture
          </p>
          <h2 style={{ marginTop: 0, fontSize: '1.4rem', color: '#1a1a2e' }}>
            These problems will use a <span style={{ fontWeight: 800 }}>hybrid compute platform</span>
          </h2>

          <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '1rem', flexWrap: 'wrap', marginTop: '1.5rem' }}>
            {/* AI */}
            <div style={{
              width: '180px', padding: '1.25rem', borderRadius: '12px', background: 'white', boxShadow: '0 2px 12px rgba(0,0,0,0.06)',
              borderTop: '4px solid #e74c8b', textAlign: 'center',
            }}>
              <div style={{ fontSize: '2rem', marginBottom: '0.5rem' }}>🧠</div>
              <div style={{ fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.08em', color: '#6b7280' }}>Intelligent</div>
              <div style={{ fontSize: '1rem', fontWeight: 700, color: '#1a1a2e' }}>Artificial Intelligence</div>
            </div>

            {/* Connectors */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
              <div style={{ width: '40px', height: '3px', background: '#e74c8b', borderRadius: '2px' }} />
              <div style={{ width: '40px', height: '3px', background: '#a855f7', borderRadius: '2px' }} />
              <div style={{ width: '40px', height: '3px', background: '#3b82f6', borderRadius: '2px' }} />
            </div>

            {/* Quantum */}
            <div style={{
              width: '200px', padding: '1.5rem', borderRadius: '50%', background: 'linear-gradient(135deg, #1e40af 0%, #3b82f6 50%, #06b6d4 100%)',
              boxShadow: '0 4px 20px rgba(59,130,246,0.3)', textAlign: 'center',
              aspectRatio: '1', display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center',
            }}>
              <div style={{ fontSize: '0.6rem', textTransform: 'uppercase', letterSpacing: '0.1em', color: '#bfdbfe' }}>Fast and Reliable</div>
              <div style={{ fontSize: '1.2rem', fontWeight: 700, color: 'white' }}>Quantum</div>
            </div>

            {/* Connectors */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
              <div style={{ width: '40px', height: '3px', background: '#3b82f6', borderRadius: '2px' }} />
              <div style={{ width: '40px', height: '3px', background: '#a855f7', borderRadius: '2px' }} />
              <div style={{ width: '40px', height: '3px', background: '#10b981', borderRadius: '2px' }} />
            </div>

            {/* HPC */}
            <div style={{
              width: '180px', padding: '1.25rem', borderRadius: '12px', background: 'white', boxShadow: '0 2px 12px rgba(0,0,0,0.06)',
              borderTop: '4px solid #10b981', textAlign: 'center',
            }}>
              <div style={{ fontSize: '2rem', marginBottom: '0.5rem' }}>⚡</div>
              <div style={{ fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.08em', color: '#6b7280' }}>Advanced</div>
              <div style={{ fontSize: '1rem', fontWeight: 700, color: '#1a1a2e' }}>High Performance Compute</div>
            </div>
          </div>

          <p style={{ fontSize: '0.8rem', color: '#9ca3af', marginTop: '1.25rem', marginBottom: 0 }}>
            Based on Dr. Matthias Troyer&apos;s &ldquo;Building the Modern Quantum Architecture&rdquo; series &mdash;{' '}
            <a href="https://quantum.microsoft.com/en-us/insights/industry-insights/quantum-architecture-series" target="_blank" rel="noopener noreferrer" style={{ color: '#667eea', textDecoration: 'none' }}>
              quantum.microsoft.com
            </a>
          </p>
        </section>

        <footer style={{ marginTop: '4rem', padding: '1.5rem 0', borderTop: '1px solid #ddd', textAlign: 'center', color: '#999' }}>
          <p style={{ margin: 0 }}>
            Powered by Azure AI Foundry model router + Azure AI Search | <Link href="/" style={{ color: '#0070f3', textDecoration: 'none' }}>Dashboard</Link>
          </p>
        </footer>
      </main>
    </>
  );
}
