import Foundation

/// Local sampling metadata, NOT an agreed backend wire format. Uptime is local
/// monotonic receipt time, not camera exposure time or a server timestamp.
struct StreamingFrame: Sendable {
    let sequence: UInt64
    let capturedUptime: TimeInterval
    let image: CameraFrame
}

/// A single replaceable latest slot. Reading does not consume snapshot evidence.
protocol CameraFrameSource: AnyObject, Sendable {
    var latestStreamingFrame: StreamingFrame? { get }
}
