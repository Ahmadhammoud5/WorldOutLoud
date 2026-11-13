import Foundation

/// One immutable in-memory snapshot. Presentation time is the camera media clock,
/// not Unix time; receivedAt is wall-clock receipt time, not exposure time.
struct CameraFrame: Sendable {
    let jpegData: Data
    let receivedAt: Date
    let presentationTimeSeconds: Double
    let width: Int
    let height: Int
}
