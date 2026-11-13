export type Language = 'en' | 'fr' | 'ar';
export type Scenario = 'standard' | 'empty' | 'failure';
export type FeedState = 'disconnected' | 'connecting' | 'connected' | 'error';
export type Scene = 'entrance' | 'notice' | 'sign';
export interface Frame {
  id: string; timestamp: string; status: 'processed' | 'queued' | 'failed';
  preview?: Scene; objects: { label: string; confidence?: number }[];
  ocr?: { text: string; language: Language; confidence?: number };
  origin: 'demo' | 'backend';
}
export interface Question {
  id: string; question: string; answer: string; timestamp: string;
  language: Language | null; speechModel?: string; visionModel?: string; frameId?: string;
  evidenceMode?: string;
  origin: 'demo' | 'backend';
}
export interface SystemModule {
  id: 'backend' | 'camera' | 'ocr' | 'detection' | 'ai';
  name: string; demoState: string; realState: 'unknown'; description: string;
}
// Internal view models only. These are not a backend handshake or wire schema.
export interface LiveFeedContext {
  readonly sessionId: string;
  // The future adapter owns the agreed auth mechanism and keeps credentials
  // private. No token format, storage or HTTP endpoint is prescribed here.
  readonly authorize: (signal: AbortSignal) => Promise<void>;
}
export interface CameraFeedFrame {
  id: string;
  sequence: number;
  capturedAt?: string;
  receivedAt: string;
  jpeg: Blob;
  evidence?: { objects: Frame['objects']; ocr?: Frame['ocr'] };
}
export interface FeedEvent {
  state: FeedState;
  frame?: Frame; // Synthetic demo record, never a substitute for camera pixels.
  cameraFrame?: CameraFeedFrame;
  message?: string;
}
export interface LiveFeedService {
  readonly kind: 'demo' | 'verified-camera';
  connect(signal: AbortSignal, receive: (event: FeedEvent) => void, context?: LiveFeedContext): () => void;
  simulateFailure(): void;
}
export interface FrameHistoryService { list(signal: AbortSignal): Promise<Frame[]> }
export interface FrameDetailsService { get(id: string, signal: AbortSignal): Promise<Frame> }
export interface QuestionHistoryService { list(signal: AbortSignal): Promise<Question[]> }
export interface SystemStatusService { get(signal: AbortSignal): Promise<SystemModule[]> }
export interface DashboardServices {
  liveFeed: LiveFeedService; frames: FrameHistoryService; frameDetails: FrameDetailsService;
  questions: QuestionHistoryService; status: SystemStatusService;
}
