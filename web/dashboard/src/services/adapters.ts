import type { Question } from '../models/types';
// Pure boundary adapters only: no network requests or invented history routes.
function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid response');
  return value as Record<string, unknown>;
}
export function parseHealth(value: unknown): { httpLiveness: 'ok'; modelReadiness: 'unknown' } {
  if (record(value).status !== 'ok') throw new Error('Invalid health response');
  return { httpLiveness: 'ok', modelReadiness: 'unknown' };
}
export function mapAssistantReply(value: unknown, context: { id: string; receivedAt: string; frameId?: string }): Question {
  const r = record(value);
  for (const key of ['question', 'answer', 'speech_model', 'vision_model']) if (typeof r[key] !== 'string') throw new Error('Invalid assistant response');
  if (r.language !== null && typeof r.language !== 'string') throw new Error('Invalid assistant language');
  if (!context.id || !Number.isFinite(Date.parse(context.receivedAt))) throw new Error('Receipt context required');
  const language = r.language === 'en' || r.language === 'fr' || r.language === 'ar' ? r.language : null;
  return { id: context.id, timestamp: context.receivedAt, frameId: context.frameId, question: r.question as string, answer: r.answer as string, speechModel: r.speech_model as string, visionModel: r.vision_model as string, language, origin: 'backend' };
}
