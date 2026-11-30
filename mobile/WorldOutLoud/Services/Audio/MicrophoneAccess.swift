@preconcurrency import AVFoundation

@MainActor
protocol MicrophoneAccess {
    var permission: MicrophonePermission { get }
    func request() async -> Bool
}
@MainActor
struct SystemMicrophoneAccess: MicrophoneAccess {
    var permission: MicrophonePermission {
        // AVAudioApplication reports granted/denied/undetermined. Capture's
        // authorization additionally distinguishes an OS-managed restriction.
        if AVCaptureDevice.authorizationStatus(for: .audio) == .restricted { return .restricted }
        switch AVAudioApplication.shared.recordPermission {
        case .granted: return .granted
        case .denied: return .denied
        case .undetermined: return .notDetermined
        @unknown default: return .restricted
        }
    }
    func request() async -> Bool { await AVAudioApplication.requestRecordPermission() }
}
