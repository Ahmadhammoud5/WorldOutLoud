import Foundation

enum AudioRecordingLimits {
    static let maxDuration: TimeInterval = 60
    static let maxBytes = 10 * 1024 * 1024
    // Leave space for AAC packet padding; the decoded file must still be <=60 s.
    static let captureDuration: TimeInterval = 59.5
}
