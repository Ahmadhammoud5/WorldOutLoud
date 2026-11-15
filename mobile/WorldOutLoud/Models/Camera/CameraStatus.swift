import Foundation

enum CameraStatus: String, Sendable {
    case idle, requestingPermission, starting, running, denied, restricted
    case unavailable, simulator, interrupted, failed, stopped
}
