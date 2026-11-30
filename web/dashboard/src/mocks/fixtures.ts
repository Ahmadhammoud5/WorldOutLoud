import type { Frame, Question, SystemModule } from '../models/types';
export const frames: Frame[] = [
  { id: 'DEMO-006', timestamp: '2026-11-13T10:04:36+02:00', status: 'processed', preview: 'sign', objects: [{ label: 'Sign', confidence: .94 }, { label: 'Door', confidence: .89 }], ocr: { text: 'المكتبة', language: 'ar', confidence: .87 }, origin: 'demo' },
  { id: 'DEMO-005', timestamp: '2026-11-13T10:04:28+02:00', status: 'processed', preview: 'notice', objects: [{ label: 'Notice board', confidence: .92 }], ocr: { text: 'Bibliothèque · Ouvert de 8h à 18h', language: 'fr', confidence: .91 }, origin: 'demo' },
  { id: 'DEMO-004', timestamp: '2026-11-13T10:04:20+02:00', status: 'processed', preview: 'entrance', objects: [{ label: 'Door', confidence: .96 }, { label: 'Plant', confidence: .83 }], ocr: { text: 'LIBRARY', language: 'en', confidence: .95 }, origin: 'demo' },
  { id: 'DEMO-003', timestamp: '2026-11-13T10:04:12+02:00', status: 'queued', objects: [], origin: 'demo' },
  { id: 'DEMO-002', timestamp: '2026-11-13T10:04:04+02:00', status: 'failed', objects: [], origin: 'demo' },
  { id: 'DEMO-001', timestamp: '2026-11-13T10:03:56+02:00', status: 'processed', preview: 'entrance', objects: [{ label: 'Door' }], origin: 'demo' },
];
export const questions: Question[] = [
  { id: 'QA-003', question: 'ماذا كُتب على اللافتة؟', answer: 'تظهر كلمة «المكتبة» على اللافتة. هذا مثال توضيحي وليس نتيجة تحليل مباشر.', timestamp: '2026-11-13T10:04:40+02:00', language: 'ar', frameId: 'DEMO-006', speechModel: 'Whisper Base · fixture', visionModel: 'Qwen3-VL · fixture', origin: 'demo' },
  { id: 'QA-002', question: 'Quels sont les horaires de la bibliothèque ?', answer: 'Le panneau indique une ouverture de 8 h à 18 h. Réponse de démonstration à partir d’une illustration.', timestamp: '2026-11-13T10:04:30+02:00', language: 'fr', frameId: 'DEMO-005', speechModel: 'Whisper Base · fixture', visionModel: 'Qwen3-VL · fixture', origin: 'demo' },
  { id: 'QA-001', question: 'What is in front of me?', answer: 'The illustration shows a library entrance, a door and a plant. This is a sample answer, not current visual evidence.', timestamp: '2026-11-13T10:04:22+02:00', language: 'en', frameId: 'DEMO-004', speechModel: 'Whisper Base · fixture', visionModel: 'Qwen3-VL · fixture', origin: 'demo' },
  { id: 'QA-000', question: 'Is there any earlier evidence?', answer: 'No frame is associated with this example. A real answer must identify its evidence and uncertainty.', timestamp: '2026-11-13T10:03:20+02:00', language: 'en', origin: 'demo' },
];
export const modules: SystemModule[] = [
  { id: 'backend', name: 'FastAPI backend', demoState: 'Simulated available', realState: 'unknown', description: 'No request sent. GET /health verifies HTTP liveness only.' },
  { id: 'camera', name: 'Camera stream', demoState: 'Demo feed stopped', realState: 'unknown', description: 'Local illustrations only. No browser camera or iPhone connection.' },
  { id: 'ocr', name: 'OCR processing', demoState: 'Simulated ready', realState: 'unknown', description: 'English, French and Arabic fixtures. No OCR runs in this dashboard.' },
  { id: 'detection', name: 'Object detection', demoState: 'Simulated ready', realState: 'unknown', description: 'Illustrative labels and confidence values, not measured inference.' },
  { id: 'ai', name: 'AI inference', demoState: 'Simulated ready', realState: 'unknown', description: 'Canned answers. Model availability is not inferred from /health.' },
];
