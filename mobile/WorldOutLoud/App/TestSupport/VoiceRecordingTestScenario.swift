#if DEBUG && targetEnvironment(simulator)
import Foundation

// Simulator-only controls. No microphone, audio session, files or network.
@MainActor
enum VoiceRecordingTestScenario {
    static func model(snapshotProvider: (@MainActor () -> CameraFrame?)? = nil) -> VoiceRecordingModel? {
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "--voice-test"), args.indices.contains(index + 1) else { return nil }
        let mode = args[index + 1]
        let permission: MicrophonePermission = switch mode {
        case "denied": .denied
        case "restricted": .restricted
        case "permission": .notDetermined
        default: .granted
        }
        return VoiceRecordingModel(access: Access(permission), driver: Driver(mode: mode), snapshotProvider: snapshotProvider)
    }
    private final class Access: MicrophoneAccess {
        var permission: MicrophonePermission
        init(_ permission: MicrophonePermission) { self.permission = permission }
        func request() async -> Bool { permission = .granted; return true }
    }
    private actor Driver: AudioRecording {
        let mode: String
        var started: Date?
        init(mode: String) { self.mode = mode }
        func start(events: @escaping @Sendable (RecordingEvent) -> Void) throws {
            if mode == "failure" { throw VoiceError.session }
            started = Date()
            if mode == "interrupted" { Task { try? await Task.sleep(for: .seconds(1)); events(.interrupted) } }
        }
        func progress() -> RecordingProgress { RecordingProgress(duration: max(0, Date().timeIntervalSince(started ?? Date())), sizeBytes: 1024) }
        func stop() -> VoiceRecording {
            VoiceRecording(fileURL: FileManager.default.temporaryDirectory.appendingPathComponent("unused-voice-ui-fixture.m4a"),
                duration: max(1, Date().timeIntervalSince(started ?? Date())), sizeBytes: 1024, mimeType: "audio/mp4")
        }
        func cancel() { started = nil }
    }
}
#endif
