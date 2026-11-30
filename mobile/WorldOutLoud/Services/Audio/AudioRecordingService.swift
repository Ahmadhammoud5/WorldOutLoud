@preconcurrency import AVFoundation
import Foundation

protocol AudioRecording: Sendable {
    func start(events: @escaping @Sendable (RecordingEvent) -> Void) async throws
    func progress() async throws -> RecordingProgress
    func stop() async throws -> VoiceRecording
    func cancel() async throws
}

// A process-wide lease excludes speech and other recorder instances from the
// shared audio session. All other recorder state is confined to the service actor.
final class AudioSessionLease: @unchecked Sendable {
    static let shared = AudioSessionLease()
    private let lock = NSLock()
    private var owner: UUID?
    /// The owner is only keeping the session between two sentences: anyone may take it over at once.
    private var yieldable = false
    func acquire(_ id: UUID) -> Bool {
        lock.withLock {
            if owner != nil && !yieldable { return false }
            owner = id; yieldable = false; return true
        }
    }
    func release(_ id: UUID) { lock.withLock { if owner == id { owner = nil; yieldable = false } } }
    /// Keep the session briefly after speaking (no teardown gap before the next sentence) without blocking others.
    func linger(_ id: UUID) { lock.withLock { if owner == id { yieldable = true } } }
    func owns(_ id: UUID) -> Bool { lock.withLock { owner == id } }
}

private enum VoiceTemporaryStorage {
    static let root = FileManager.default.temporaryDirectory.appendingPathComponent("WorldOutLoudVoice", isDirectory: true)
    static let processDirectory = root.appendingPathComponent(UUID().uuidString, isDirectory: true)
    static let preparation: Result<Void, VoiceError> = {
        // Remove crash leftovers on the next entry to the voice feature. Refuse
        // new capture if cleanup fails rather than silently leaving old audio.
        do {
            if FileManager.default.fileExists(atPath: root.path) { try FileManager.default.removeItem(at: root) }
            return .success(())
        } catch { return .failure(.cleanup) }
    }()
}

// The actor alone accesses this capsule while alive. Deinit is a final cleanup
// backstop; normal lifecycle paths await cleanup and surface fixed errors.
private final class RecorderEventDelegate: NSObject, AVAudioRecorderDelegate, Sendable {
    let report: @Sendable (RecordingEvent) -> Void
    init(_ report: @escaping @Sendable (RecordingEvent) -> Void) { self.report = report }
    func audioRecorderDidFinishRecording(_ recorder: AVAudioRecorder, successfully flag: Bool) { report(flag ? .finished : .failed) }
    func audioRecorderEncodeErrorDidOccur(_ recorder: AVAudioRecorder, error: (any Error)?) { report(.failed) }
}

private final class NativeRecordingResources: @unchecked Sendable {
    let id = UUID()
    let directory = VoiceTemporaryStorage.processDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    var recorder: AVAudioRecorder?
    var observers: [NSObjectProtocol] = []
    var delegate: RecorderEventDelegate?
    var original: (AVAudioSession.Category, AVAudioSession.Mode, AVAudioSession.CategoryOptions)?
    var fileURL: URL { directory.appendingPathComponent("question.m4a") }
    var elapsed: TimeInterval = 0
    var startedAt: TimeInterval = 0

    func begin(events: @escaping @Sendable (RecordingEvent) -> Void) throws {
        guard AVAudioApplication.shared.recordPermission == .granted else { throw VoiceError.recording }
        try VoiceTemporaryStorage.preparation.get()
        guard recorder == nil, AudioSessionLease.shared.acquire(id) else { throw VoiceError.busy }
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                attributes: [.protectionKey: FileProtectionType.complete])
            var excluded = directory
            var values = URLResourceValues(); values.isExcludedFromBackup = true
            try excluded.setResourceValues(values)
            let session = AVAudioSession.sharedInstance()
            original = (session.category, session.mode, session.categoryOptions)
            do {
                // Play-and-record (speaker output) lets a short warning cue sound while a question is being
                // recorded, as on the web; speech output still never overlaps recording (exclusive lease).
                try session.setCategory(.playAndRecord, mode: .measurement, options: [.defaultToSpeaker])
                try session.setActive(true)
            } catch { throw VoiceError.session }
            let recorder = try AVAudioRecorder(url: fileURL, settings: AudioRecordingLimits.settings)
            recorder.isMeteringEnabled = true
            self.recorder = recorder
            let delegate = RecorderEventDelegate(events)
            self.delegate = delegate
            recorder.delegate = delegate
            startedAt = ProcessInfo.processInfo.systemUptime
            guard recorder.record(forDuration: AudioRecordingLimits.captureDuration) else { throw VoiceError.recording }
            observe(AVAudioSession.interruptionNotification, session: session, events: events) { note in
                let raw = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt
                return raw == AVAudioSession.InterruptionType.began.rawValue
            }
            observe(AVAudioSession.routeChangeNotification, session: session, events: events) { note in
                let raw = note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt
                return raw != AVAudioSession.RouteChangeReason.categoryChange.rawValue
            }
            observe(AVAudioSession.mediaServicesWereResetNotification, session: session, events: events) { _ in true }
            observe(AVAudioSession.mediaServicesWereLostNotification, session: session, events: events) { _ in true }
        } catch {
            // Always attempt both restoration and deletion, even on partial start.
            let originalError = error as? VoiceError ?? .recording
            do { try discard() } catch { throw error }
            throw originalError
        }
    }

    private func observe(_ name: Notification.Name, session: AVAudioSession,
                         events: @escaping @Sendable (RecordingEvent) -> Void, shouldInterrupt: @escaping @Sendable (Notification) -> Bool) {
        observers.append(NotificationCenter.default.addObserver(forName: name, object: session, queue: nil) { note in
            if shouldInterrupt(note) { events(.interrupted) }
        })
    }

    func finishCapture() throws {
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers.removeAll()
        recorder?.delegate = nil
        elapsed = max(elapsed, recorder?.currentTime ?? 0)
        recorder?.stop()
        recorder = nil
        delegate = nil
        defer { AudioSessionLease.shared.release(id) }
        if let (category, mode, options) = original {
            original = nil
            let session = AVAudioSession.sharedInstance()
            var failed = false
            do { try session.setActive(false, options: .notifyOthersOnDeactivation) } catch { failed = true }
            do { try session.setCategory(category, mode: mode, options: options) } catch { failed = true }
            if failed { throw VoiceError.session }
        }
    }

    func discard() throws {
        var failure: VoiceError?
        do { try finishCapture() } catch { failure = .session }
        do {
            if FileManager.default.fileExists(atPath: directory.path) { try FileManager.default.removeItem(at: directory) }
        } catch { failure = .cleanup }
        elapsed = 0
        if let failure { throw failure }
    }

    deinit { try? discard() }
}

actor NativeAudioRecording: AudioRecording {
    private let resources = NativeRecordingResources()
    private var active = false
    func start(events: @escaping @Sendable (RecordingEvent) -> Void) throws {
        guard !active else { throw VoiceError.busy }
        try Task.checkCancellation()
        try resources.discard() // Replaces and deletes the previous stopped file.
        try resources.begin(events: events)
        active = true
    }
    func progress() throws -> RecordingProgress {
        guard active else { throw VoiceError.recording }
        resources.elapsed = max(resources.elapsed, resources.recorder?.currentTime ?? 0,
            ProcessInfo.processInfo.systemUptime - resources.startedAt)
        // Deadline/stop detection is independent of delegate delivery and wall clock.
        guard resources.recorder?.isRecording == true || resources.elapsed >= AudioRecordingLimits.captureDuration else {
            throw VoiceError.recording
        }
        let bytes = (try? resources.fileURL.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
        guard bytes < AudioRecordingLimits.maxBytes else { throw VoiceError.size }
        resources.recorder?.updateMeters()
        return RecordingProgress(duration: resources.elapsed, sizeBytes: bytes, averagePower: resources.recorder?.averagePower(forChannel: 0))
    }
    func stop() throws -> VoiceRecording {
        guard active else { throw VoiceError.recording }
        active = false
        do {
            try resources.finishCapture()
            return try AudioRecordingLimits.validate(resources.fileURL)
        } catch {
            let failure = error
            try resources.discard()
            throw failure
        }
    }
    func cancel() throws { active = false; try resources.discard() }
}
