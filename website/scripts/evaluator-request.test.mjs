import assert from 'node:assert/strict';
import test from 'node:test';
import { requestEvaluation } from '../lib/evaluatorRequest.ts';

const body = { problem: 'Compare two portfolios', generate_code: false };
const decision = {
  verdict: 'HPC_PREFERRED', recommended_platform: 'HPC', confidence: 0.8,
  platform_reason: 'Classical optimisation',
};
const answer = {
  ...decision, advantage_class: 'none', recommended_algorithm: 'Classical solver',
  troyer_filters: {}, red_flags: [], hpc_alternative: 'HPC', similar_problems: [],
  explanation: 'A café portfolio', references: ['A reference'],
};
const line = (type, data) => JSON.stringify({ type, data }) + '\n';
const first = line('verdict', decision);
const headers = { 'Content-Type': 'application/x-ndjson; charset=utf-8' };

test('a fragmented decision is visible while the final response is still withheld', async () => {
  const { promise: visible, resolve: show } = Promise.withResolvers();
  const { readable, writable } = new TransformStream();
  const writer = writable.getWriter();
  const bytes = new TextEncoder();
  const requests = [];
  const pending = requestEvaluation('/api/evaluate', body, 2000, async (_url, init) => {
    requests.push(JSON.parse(init.body));
    return new Response(readable, { headers });
  }, show);
  await writer.write(bytes.encode(first.slice(0, 7)));
  await writer.write(bytes.encode(first.slice(7)));
  const early = await Promise.race([visible, pending, new Promise((_, reject) => {
    setTimeout(() => reject(new Error('Still waiting for the routing decision')), 1000).unref();
  })]);
  assert.deepEqual(early, decision);
  assert.deepEqual(requests, [{ ...body, stream: true }]);
  const final = bytes.encode(line('result', answer));
  const split = final.indexOf(0xc3) + 1;
  await writer.write(final.slice(0, split));
  await writer.write(final.slice(split));
  await writer.close();
  assert.deepEqual(await pending, answer);
});

test('an older JSON server completes the same request without a second submission', async () => {
  let calls = 0;
  const result = await requestEvaluation('/api/evaluate', body, 1000, async () => {
    calls++;
    return Response.json(answer);
  }, () => assert.fail('a JSON response has no preview'));
  assert.deepEqual(result, answer);
  assert.equal(calls, 1);
});

test('reject a truncated, failed or contradictory stream, including coalesced lines', async () => {
  for (const [tail, kind] of [
    ['', 'invalid_response'],
    [JSON.stringify({ type: 'error', detail: 'internal detail' }) + '\n', 'evaluation'],
    [line('result', { ...answer, verdict: 'QUANTUM_ADVANTAGE' }), 'invalid_response'],
    [line('result', decision), 'invalid_response'],
  ]) {
    const previews = [];
    const response = new Response(first + tail, { headers });
    await assert.rejects(
      requestEvaluation('/api/evaluate', body, 1000, async () => response, v => previews.push(v)),
      error => error.kind === kind && !error.message.includes('internal detail'),
    );
    assert.deepEqual(previews, [decision]);
  }
});

test('the request deadline still applies after the decision arrives', async () => {
  const previews = [];
  const stalled = async (_url, { signal }) => new Response(new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(first));
      signal.addEventListener('abort', () => controller.error(signal.reason));
    },
  }), { headers });
  await assert.rejects(
    requestEvaluation('/api/evaluate', body, 50, stalled, v => previews.push(v)),
    { kind: 'timeout' },
  );
  assert.deepEqual(previews, [decision]);
});
