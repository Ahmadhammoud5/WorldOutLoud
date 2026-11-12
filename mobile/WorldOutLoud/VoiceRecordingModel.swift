@preconcurrency import AVFoundation
import Combine
import Foundation

enum MicrophonePermission: Sendable { case notDetermined, granted, denied, restricted }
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

@MainActor
final class VoiceRecordingModel: ObservableObject {
    @Published private(set) var state: VoiceState = .permissionNeeded
    @Published private(set) var elapsed: TimeInterval = 0
    @Published private(set) var recording: VoiceRecording?
    @Published private(set) var message: String?
    private let access: any MicrophoneAccess
    private let driver: any AudioRecording
    private let automaticallyMonitor: Bool
    private var operation: Task<Void, Never>?
    private var monitor: Task<Void, Never>?
    private var generation = 0
    private var permissionPending = false

    var canRecord: Bool { [.ready, .stopped, .interrupted, .failed].contains(state) && access.permission == .granted }
    var canCancel: Bool { [.starting, .recording, .stopping, .stopped, .failed, .interrupted].contains(state) }
    var remaining: Int { max(0, 60 - Int(elapsed.rounded(.down))) }

    init(access: any MicrophoneAccess = SystemMicrophoneAccess(),
         driver: any AudioRecording = NativeAudioRecording(), automaticallyMonitor: Bool = true) {
        self.access = access; self.driver = driver; self.automaticallyMonitor = automaticallyMonitor
        refreshPermission()
    }
    deinit {
        operation?.cancel(); monitor?.cancel()
        let driver = driver
        Task { try? await driver.cancel() }
    }

    func refreshPermission() {
        guard !permissionPending, ![.starting, .recording, .stopping, .cleaning, .stopped].contains(state) else { return }
        switch access.permission {
        case .notDetermined: state = .permissionNeeded
        case .granted: if state != .failed && state != .interrupted { state = .ready }
        case .denied: state = .denied
        case .restricted: state = .restricted
        }
    }
    func requestPermission() {
        guard state == .permissionNeeded, !permissionPending else { return }
        permissionPending = true
        state = .requestingPermission
        operation = Task { [weak self, access] in
            _ = await access.request()
            guard let self else { return }
            self.permissionPending = false
            // Permission completion can never start recording, including after exit.
            if self.state == .requestingPermission { self.state = .permissionNeeded; self.refreshPermission() }
        }
    }
    func record() {
        guard canRecord else { refreshPermission(); return }
        generation += 1
        let token = generation, driver = driver
        state = .starting; message = nil; recording = nil; elapsed = 0
        operation = Task { [weak self] in
            do {
                try Task.checkCancellation()
                try await driver.start { [weak self] event in
                    Task { @MainActor [weak self] in self?.receive(event, token: token) }
                }
                guard let self, self.generation == token, !Task.isCancelled, self.state == .starting else { return }
                self.state = .recording
                self.operation = nil
                if self.automaticallyMonitor { self.beginMonitoring(token: token) }
            } catch {
                guard let self, self.generation == token else { return }
                self.fail(error)
            }
        }
    }
    private func beginMonitoring(token: Int) {
        monitor = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .milliseconds(200)) } catch { return }
                guard let self, self.generation == token, self.state == .recording else { return }
                await self.checkProgress()
            }
        }
    }
    func checkProgress() async {
        guard state == .recording else { return }
        let token = generation
        do {
            let progress = try await driver.progress()
            guard token == generation, state == .recording else { return }
            guard progress.duration.isFinite, progress.duration >= 0 else { throw VoiceError.recording }
            guard progress.sizeBytes < AudioRecordingLimits.maxBytes else { throw VoiceError.size }
            elapsed = min(progress.duration, 60)
            if progress.duration >= AudioRecordingLimits.captureDuration { stop() }
        } catch { if token == generation && state == .recording { fail(error) } }
    }
    func stop() {
        guard state == .recording || state == .starting else { return }
        // A completion delegate may arrive before the start task resumes.
        state = .stopping; monitor?.cancel(); monitor = nil
        let token = generation, driver = driver
        operation = Task { [weak self] in
            do {
                let result = try await driver.stop()
                guard let self, self.generation == token, !Task.isCancelled else { return }
                guard result.duration.isFinite, result.duration > 0 else { throw VoiceError.invalidFile }
                guard result.duration <= 60 else { throw VoiceError.duration }
                guard result.sizeBytes > 0 else { throw VoiceError.invalidFile }
                guard result.sizeBytes <= AudioRecordingLimits.maxBytes else { throw VoiceError.size }
                self.recording = result; self.elapsed = result.duration; self.state = .stopped
                self.message = "Recording is ready locally. No audio has been uploaded."
                self.operation = nil
            } catch { if let self, self.generation == token { self.fail(error) } }
        }
    }
    private func receive(_ event: RecordingEvent, token: Int) {
        guard token == generation, state == .starting || state == .recording else { return }
        switch event {
        case .finished: stop()
        case .interrupted: cleanup(next: .interrupted, message: "The audio route or session changed. The recording was discarded. Press Record to start again.")
        case .failed: fail(VoiceError.recording)
        }
    }
    private func fail(_ error: any Error) {
        cleanup(next: .failed, message: (error as? VoiceError ?? .recording).localizedDescription)
    }
    func cancel() { cleanup(next: .ready, message: "Recording cancelled. Temporary audio removed.") }
    func leave() { cleanup(next: .ready, message: nil) }
    func becameInactive() {
        guard state != .requestingPermission else { return }
        cleanup(next: .interrupted, message: "Temporary audio was discarded when the app became inactive. Press Record to start again.")
    }
    private func cleanup(next: VoiceState, message: String?) {
        generation += 1
        let token = generation, driver = driver
        operation?.cancel(); monitor?.cancel(); monitor = nil
        recording = nil; elapsed = 0; state = .cleaning; self.message = nil
        operation = Task { [weak self] in
            do {
                try await driver.cancel()
                guard let self, self.generation == token else { return }
                self.state = next; self.message = message; self.operation = nil
                self.refreshPermission()
            } catch {
                guard let self, self.generation == token else { return }
                self.state = .failed; self.message = (error as? VoiceError ?? .cleanup).localizedDescription
                self.operation = nil
            }
        }
    }
}
