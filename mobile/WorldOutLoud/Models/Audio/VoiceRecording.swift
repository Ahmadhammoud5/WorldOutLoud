import Foundation

struct VoiceRecording: Equatable, Sendable {
    // Borrowed URL: the recorder owns it until cancel, replacement or cleanup.
    let fileURL: URL
    let duration: TimeInterval
    let sizeBytes: Int
    let mimeType: String
}

enum VoiceError: Error, LocalizedError, Equatable {
    case session, recording, invalidFile, duration, size, cleanup, busy
    var errorDescription: String? {
        switch self {
        case .session: "The audio session could not be prepared or restored. Close this screen and try again."
        case .recording: "Recording failed. Check the microphone and try again."
        case .invalidFile: "No readable audio was recorded. Please record again."
        case .duration: "The recording exceeds 60 seconds. Please record again."
        case .size: "The recording reached the 10 MiB limit and was discarded. Please record again."
        case .cleanup: "Temporary audio could not be removed. Close this screen and retry cleanup."
        case .busy: "Another recording is already active. Stop it before recording again."
        }
    }
}

enum RecordingEvent: Sendable { case finished, interrupted, failed }
struct RecordingProgress: Sendable { let duration: TimeInterval; let sizeBytes: Int; var averagePower: Float? = nil }
