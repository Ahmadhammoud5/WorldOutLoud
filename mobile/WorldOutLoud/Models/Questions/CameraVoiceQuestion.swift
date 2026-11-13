import Foundation

/// Local draft; uploaded only on explicit Send to AI. The recorder owns the audio file; its URL is borrowed until
/// cancellation, replacement, interruption or dismissal. The JPEG stays in memory.
struct CameraVoiceQuestion: Sendable {
    let snapshot: CameraFrame
    let audio: VoiceRecording
}
