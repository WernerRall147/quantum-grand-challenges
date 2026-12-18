/**
 * One call to the evaluator API, with a deadline and a named failure.
 *
 * Every failure used to render the same DEMO MODE card, whose text blamed a static site
 * with no backend. The live API does exist, and a timeout, an HTTP 500 and an unreachable
 * host are different problems, so each is now reported as itself.
 */

export type EvaluatorFailureKind = 'timeout' | 'http' | 'network' | 'invalid_response' | 'evaluation';

export interface RoutingDecision {
  verdict: string;
  confidence: number;
  recommended_platform?: string;
  platform_reason?: string;
}

export interface EvaluationResponse extends RoutingDecision {
  advantage_class: string;
  recommended_algorithm: string;
  troyer_filters: Record<string, boolean>;
  red_flags: string[];
  hpc_alternative: string;
  explanation: string;
  similar_problems: string[];
  references: string[];
}

export class EvaluatorRequestError extends Error {
  readonly kind: EvaluatorFailureKind;
  readonly status?: number;

  constructor(kind: EvaluatorFailureKind, message: string, status?: number) {
    super(message);
    this.name = 'EvaluatorRequestError';
    this.kind = kind;
    this.status = status;
  }
}

// The model call alone has been seen at 98 s (docs/AzureFriday/deck-notes.md), and code
// generation adds compilation, retries and resource estimation on top of it.
export const EVALUATE_TIMEOUT_MS = 150_000;
export const GENERATE_TIMEOUT_MS = 300_000;

function timedOut(timeoutMs: number): EvaluatorRequestError {
  return new EvaluatorRequestError(
    'timeout',
    `The full assessment did not arrive within ${Math.round(timeoutMs / 1000)} seconds.`,
  );
}

function isObject(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function isDecision(value: unknown): value is RoutingDecision {
  return isObject(value) &&
    typeof value.verdict === 'string' &&
    ['QUANTUM_ADVANTAGE', 'HPC_PREFERRED', 'AI_ML_PREFERRED', 'INCONCLUSIVE'].includes(value.verdict) &&
    typeof value.confidence === 'number' && value.confidence >= 0 && value.confidence <= 1 &&
    (value.recommended_platform === undefined || typeof value.recommended_platform === 'string') &&
    (value.platform_reason === undefined || typeof value.platform_reason === 'string');
}

function isResult(value: unknown): value is EvaluationResponse {
  return isObject(value) && isDecision(value) &&
    typeof value.explanation === 'string' && typeof value.advantage_class === 'string' &&
    typeof value.recommended_algorithm === 'string' && typeof value.hpc_alternative === 'string' &&
    isObject(value.troyer_filters) && Object.values(value.troyer_filters).every(v => typeof v === 'boolean') &&
    [value.red_flags, value.similar_problems, value.references].every(
      list => Array.isArray(list) && list.every(item => typeof item === 'string'),
    );
}

function parseMessage(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new EvaluatorRequestError('invalid_response', 'The evaluator sent an unreadable message.');
  }
}

async function readStream(res: Response, onVerdict: (decision: RoutingDecision) => void): Promise<EvaluationResponse> {
  if (!res.body) throw new EvaluatorRequestError('invalid_response', 'The response stream was empty.');
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let decision: RoutingDecision | undefined;
  let result: EvaluationResponse | undefined;

  try {
    // Transport chunks can split a UTF-8 character or contain both records.
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const line of lines) {
        if (!line.trim()) continue;
        const message = parseMessage(line);
        if (!isObject(message) || result) {
          throw new EvaluatorRequestError('invalid_response', 'Unexpected evaluation message.');
        }
        if (message.type === 'error') {
          throw new EvaluatorRequestError('evaluation', 'The evaluator could not finish the assessment.');
        }
        if (!decision && message.type === 'verdict' && isDecision(message.data) &&
            message.data.recommended_platform && typeof message.data.platform_reason === 'string') {
          decision = message.data;
          onVerdict(decision);
        } else if (decision && message.type === 'result' && isResult(message.data)) {
          result = message.data;
          if (result.verdict !== decision.verdict || result.confidence !== decision.confidence ||
              result.recommended_platform !== decision.recommended_platform ||
              result.platform_reason !== decision.platform_reason) {
            throw new EvaluatorRequestError('invalid_response', 'The assessment did not match the routing decision.');
          }
        } else {
          throw new EvaluatorRequestError('invalid_response', 'Unexpected evaluation message.');
        }
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
  if (!result || buffer.trim()) {
    throw new EvaluatorRequestError('invalid_response', 'The response ended without a complete assessment.');
  }
  return result;
}

export async function requestEvaluation(
  url: string,
  body: { problem: string; generate_code: boolean },
  timeoutMs: number,
  fetchImpl: typeof fetch = fetch,
  onVerdict?: (decision: RoutingDecision) => void,
): Promise<EvaluationResponse> {
  const controller = new AbortController();
  // The deadline covers reading the body too: a server that sends headers and then
  // stalls would otherwise hang the page as surely as one that never answers.
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let res: Response;
    try {
      res = await fetchImpl(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(onVerdict ? { ...body, stream: true } : body),
        signal: controller.signal,
      });
    } catch {
      throw controller.signal.aborted
        ? timedOut(timeoutMs)
        : new EvaluatorRequestError('network', 'The evaluator could not be reached.');
    }

    if (!res.ok) {
      throw new EvaluatorRequestError('http', `The evaluator returned HTTP ${res.status}.`, res.status);
    }

    try {
      if (onVerdict && res.headers.get('content-type')?.split(';')[0].trim() === 'application/x-ndjson') {
        return await readStream(res, onVerdict);
      }
      // During rollout the previous API ignores `stream` and returns one JSON result.
      const data = parseMessage(await res.text());
      if (!isResult(data)) {
        throw new EvaluatorRequestError('invalid_response', 'The evaluator returned an incomplete result.');
      }
      return data;
    } catch (error) {
      if (error instanceof EvaluatorRequestError) {
        controller.abort();
        throw error;
      }
      throw controller.signal.aborted
        ? timedOut(timeoutMs)
        : new EvaluatorRequestError('network', 'The connection dropped before the answer arrived.');
    }
  } finally {
    clearTimeout(timer);
  }
}
