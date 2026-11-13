enum VoiceState: Equatable {
    case permissionNeeded, requestingPermission, ready, starting, recording, stopping, stopped
    case denied, restricted, interrupted, failed, cleaning
    var title: String {
        switch self {
        case .permissionNeeded: "Microphone permission needed"
        case .requestingPermission: "Waiting for microphone permission"
        case .ready: "Ready to record"
        case .starting: "Preparing microphone"
        case .recording: "Recording"
        case .stopping: "Checking recording"
        case .stopped: "Recording stopped"
        case .denied: "Microphone access denied"
        case .restricted: "Microphone access restricted"
        case .interrupted: "Recording interrupted"
        case .failed: "Recording unavailable"
        case .cleaning: "Removing temporary audio"
        }
    }
}
