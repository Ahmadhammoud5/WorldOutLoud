import SwiftUI
import Combine
import UIKit

/// Capture settings the Live model asks the camera factory for (web openCamera + sampling).
struct NativeCameraConfiguration: Equatable, Sendable {
    var quality = 0.8
    /// Live samples: 960 px on the long side; 1280 only while the backend asks for detail (unread text).
    var maxDimension = 960.0
    var minimumInterval = 0.3
    var lowPower = false
    var front = false
}

/// The unified, voice-first Live assistant (web components/LiveAssistant.tsx + services/desktopTesting.ts +
/// LocalWorkspace.tsx), native: SwiftUI/AVFoundation/AVSpeechSynthesizer, the shared backend does the AI work.
///
/// One camera stream feeds obstacle warnings, the privacy preview, visual memory and question evidence. Camera
/// streaming never waits for a question: frames go one at a time from the newest slot while questions, speech and
/// memory reads run on their own tasks.
@MainActor
final class NativeLiveModel: ObservableObject {
    enum State: String { case disconnected = "Disconnected", checking = "Checking connection", ready = "Ready to pair", pairing = "Pairing", paired = "Paired — awaiting consent", starting = "Starting session", live = "Live", reconnecting = "Reconnecting", expired = "Session expired — pair or start again", stopped = "Stopped", error = "Error" }
    struct Turn: Identifiable, Equatable { let id: String; let answer: NativeAnswer }
    struct LogEntry: Identifiable, Equatable { let id = UUID(); let at: Date; let text: String; let outcome: String }
    struct Banner: Equatable { let text: String; let language: String?; let at: Date }
    struct Counts: Equatable {
        var busy = 0, network = 0, failed = 0, stale = 0, skipped = 0, degraded = 0, detail = 0, timeout = 0
        var motion_blur = 0, blur = 0, plain = 0, bright = 0, dark = 0
        mutating func issue(_ name: String?) {
            switch name { case "motion_blur": motion_blur += 1; case "blur": blur += 1; case "plain": plain += 1; case "bright": bright += 1; case "dark": dark += 1; default: break }
        }
    }
    /// Phone-measured stages of the latest spoken reply (ms).
    struct VoiceTiming: Equatable { var endSilenceMs: Int; var requestMs: Int; var serverMs: Int?; var firstPhraseMs: Int?; var speechStartMs: Int?; var perceivedMs: Int? }
    private enum ServerSpeech { case phrase(String), alert(Int), question(Int), audio(Data) }
    /// Answers in the laptop's natural voice: chosen in Settings and offered by the backend for this language.
    private func laptopVoice(_ language: AnswerLanguage) -> Bool {
        prefs.voiceIdentifier == LiveVoiceChoice.laptop && sessionStatus?.speech_natural_voices?[language.rawValue] != nil
    }
    private struct Held { let alert: NativeAlert; let at: Date; let capturedAt: Date?; var toned = false }

    // MARK: Connection and consent
    @Published var address: String
    @Published var code = ""
    @Published var consent = false
    @Published private(set) var state: State = .disconnected
    @Published private(set) var message = "Connect to your computer using its trusted HTTPS LAN address."
    @Published private(set) var lastError: String?
    @Published private(set) var backendReachable: Bool?
    @Published private(set) var cleanupPending = false
    // MARK: Preferences (web LivePrefs + display); the microphone switch persists on its own (`nativeMicEnabled`).
    @Published private(set) var prefs: LivePreferences
    @Published private(set) var micEnabled: Bool
    @Published private(set) var micPermission: MicPermission = .unknown
    @Published private(set) var switchingLanguage: UILanguage?
    // MARK: Live state
    @Published private(set) var camera: CameraManager
    @Published private(set) var preview: UIImage?
    @Published private(set) var smoothPreview: UIImage?
    @Published private(set) var previewStats = SmoothPreviewRenderer.Stats()
    @Published private(set) var privacyStatus = "No verified preview"
    @Published private(set) var privacy: NativePrivacy?
    @Published private(set) var awareness: NativeAwareness?
    @Published private(set) var awarenessAt: Date?
    @Published private(set) var quality: NativeQuality?
    @Published private(set) var currentAt: Date?
    @Published private(set) var storedAt: Date?
    @Published private(set) var banner: Banner?
    @Published private(set) var connectionLost = false
    @Published private(set) var answer: NativeAnswer?
    @Published private(set) var turns: [Turn] = []
    @Published private(set) var processing = false
    @Published private(set) var preparingSpeech = false
    @Published private(set) var speakingKind: SpeechKind?
    @Published private(set) var hearing = false
    @Published private(set) var manualCapture = false
    /// Automatic listening paused after repeated microphone or question failures.
    @Published private(set) var micFault: String?
    @Published private(set) var notice: String?
    /// Status for VoiceOver when the app voice is off (screen-reader mode).
    @Published private(set) var announcement = ""
    @Published private(set) var historicalFrame: Int?
    @Published private(set) var testResult: String?
    @Published private(set) var startedAt: Date?
    // MARK: Memory (this session only)
    @Published private(set) var frames: [NativeStoredFrame] = []
    @Published private(set) var events: [NativeEvent] = []
    @Published private(set) var questions: [NativeQuestionRecord] = []
    var memoryVisible = false { didSet { if memoryVisible && !oldValue { refreshSoon() } } }
    /// Last memory refresh problem (shown on the Memory screen; never replaces the Live status message).
    @Published private(set) var memoryStatus: String?
    // MARK: Diagnostics
    @Published private(set) var sent = 0
    @Published private(set) var acknowledged = 0
    @Published private(set) var processed = 0
    @Published private(set) var rejected = 0
    @Published private(set) var stored = 0
    @Published private(set) var dropped = 0
    @Published private(set) var captured = 0
    @Published private(set) var counts = Counts()
    @Published private(set) var lastSequence: UInt64?
    @Published private(set) var lastReason: String?
    @Published private(set) var roundTrip: Double?
    @Published private(set) var lastQuestionRoundTrip: Double?
    @Published private(set) var timings: [String: Double]?
    @Published private(set) var resolution = "Unavailable"
    @Published private(set) var runtime: NativeRuntime?
    @Published private(set) var sessionStatus: NativeSessionStatus?
    @Published private(set) var warningLog: [LogEntry] = []
    @Published private(set) var voiceTiming: VoiceTiming?
    @Published private(set) var motionReading = LiveMotionSensor.Reading()
    @Published private(set) var previewFrames = 0
    @Published private(set) var uploadedBytes = 0
    private(set) var analysisTimes: [Date] = []
    private var endedAt: Date?

    let voice: VoiceRecordingModel
    let speech: AnswerSpeechService
    let player = LiveAudioPlayer()
    let motion = LiveMotionSensor()
    let renderer = SmoothPreviewRenderer()
    private let transport: any HTTPTransport
    private let microphone: any MicrophoneAccess
    private let cameraFactory: @MainActor (NativeCameraConfiguration) -> CameraManager
    private let defaults: UserDefaults
    private let fixture: Bool
    private var api: NativeAPI?
    private var grant: NativeGrant?
    private var session: NativeSession?
    private var pendingCleanup: (NativeAPI, String, Bool)?
    private var cleanupRunning = false
    private var operation: Task<Void,Never>?
    private var connectionProbe: Task<Void,Never>?
    private var pump: Task<Void,Never>?
    private var monitor: Task<Void,Never>?
    private var poller: Task<Void,Never>?
    private var question: Task<Void,Never>?
    private var previewDeadline: Task<Void,Never>?
    private var holdTask: Task<Void,Never>?
    private var serverSpeechTask: Task<Void,Never>?
    private var languageTask: Task<Void,Never>?
    private var subscriptions: Set<AnyCancellable> = []
    private var cameraSubscription: AnyCancellable?
    /// Live run (changes on every Start/Stop) and session epoch (changes when the session is replaced).
    private var generation = UUID()
    private var epoch = UUID()
    private var micGeneration = UUID()
    private var arbiter: SpeechArbiter!
    private var playbackEpoch = 0
    private var previewAt: Date?
    private var lastAckAt: Date?
    private var lastObservedSequence: UInt64?
    private var wireSequence: UInt64 = 0
    private var cameraEpoch = 0
    private var detailLeft = 0
    private var networkFailures = 0
    private var analysisFailures = 0
    private var analysedOnce = false
    private var lastRenewal: Date?
    private var vad: NativeVoiceActivity
    private var lastVadTick: Date?
    private var autoSubmit = false
    private var audioWasBusy = false
    private var audioEndedAt: Date?
    private var cueOnOpen = false
    private var announcedReady = false
    private var micFailures = 0
    private var questionFailures = 0
    private var answerGroup = 0
    private var held: [Held] = []
    private var limited = LimitedRecord()
    private var saidBattery = false
    private var saidMicFault: String?
    private var preparedAt = Date.distantPast
    private var prefetchedAt = Date.distantPast
    private var runtimeAt = Date.distantPast
    private var memoryAt = Date.distantPast
    private var firstPhraseAt: Date?
    private var answerReceivedAt: Date?
    private var utteranceEndedAt: Date?
    private var soundStartedAt: Date?
    private var memoryRefresh: Task<Void,Never>?
    /// Why Live ended by itself (kept visible after the deletion is confirmed).
    private var stopReason: String?

    var isPaired: Bool { grant != nil }
    var isLive: Bool { state == .live || state == .reconnecting }
    var busy: Bool { [.checking,.pairing,.starting].contains(state) }
    var handsFree: Bool { prefs.handsFree }
    var canRecord: Bool { state == .live && !processing && !speech.isSpeaking }
    var sessionExpiry: String { session?.expires_at ?? "No session" }
    var previewFresh: Bool { previewAt.map { Date().timeIntervalSince($0) <= 3 } ?? false }
    var transmissionRate: Double? { startedAt.map { Double(sent) / max(1,(endedAt ?? Date()).timeIntervalSince($0)) } }
    var previewRate: Double? { startedAt.map { Double(previewFrames) / max(1,(endedAt ?? Date()).timeIntervalSince($0)) } }
    var analysisRate: Double { Double(analysisTimes.filter { Date().timeIntervalSince($0) < 5 }.count) / 5 }
    var language: UILanguage { prefs.language }
    var text: LiveText { prefs.language.text }
    /// Speech-recognition hint: the chosen language unless automatic detection is on.
    var speechHint: String? { prefs.autoDetect ? nil : prefs.language.rawValue }
    /// Something is audible or about to be (the microphone stays closed).
    var audioBusy: Bool { (arbiter?.busy ?? false) || speech.isSpeaking || player.blocksMicrophone || preparingSpeech }
    /// The camera points where the user walks (web: automatic = the phone's back camera).
    var facingForward: Bool { prefs.facingAuto ? prefs.camera == .back : prefs.facingForward }
    /// Age of the newest capture usable as current evidence (live quality-checked or stored).
    var evidenceAge: TimeInterval? { [currentAt, storedAt].compactMap { $0 }.max().map { max(0, Date().timeIntervalSince($0)) } }
    var evidenceReady: Bool { (evidenceAge.map { $0 <= LiveRules.currentMaxAge } ?? false) && quality?.usable != false }
    var sampleInterval: Double { prefs.alertsOn ? 0.4 : 1.0 }

    init(transport: any HTTPTransport = URLSessionTransport(), camera: CameraManager = CameraManager(),
         voice: VoiceRecordingModel = VoiceRecordingModel(), speech: AnswerSpeechService = AnswerSpeechService(),
         microphone: any MicrophoneAccess = SystemMicrophoneAccess(),
         cameraFactory: (@MainActor (NativeCameraConfiguration) -> CameraManager)? = nil,
         voiceActivity: NativeVoiceActivity.Options = .init(), defaults: UserDefaults = .standard) {
        self.microphone = microphone;self.vad = NativeVoiceActivity(options: voiceActivity);self.defaults = defaults
        self.cameraFactory = cameraFactory ?? { c in
            CameraManager(controller: CameraSessionController(quality: c.quality, maxDimension: c.maxDimension, minimumInterval: c.minimumInterval,
                                                              options: .live(lowPower: c.lowPower, front: c.front)))
        }
        var testing = ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil
        #if DEBUG && targetEnvironment(simulator)
        let args = ProcessInfo.processInfo.arguments
        if let index = args.firstIndex(of: "--native-live-test") {
            self.transport = NativeFixtureTransport(scenario: args.indices.contains(index+1) ? args[index+1] : "success")
            for key in ["nativeBackendOrigin", "nativeMicEnabled", LivePreferences.key] { defaults.removeObject(forKey: key) }
            testing = true
        } else { self.transport = transport }
        #else
        self.transport = transport
        #endif
        fixture = testing
        self.camera = camera;self.voice = voice;self.speech = speech
        address = defaults.string(forKey: "nativeBackendOrigin") ?? ""
        micEnabled = defaults.object(forKey: "nativeMicEnabled") as? Bool ?? true
        prefs = testing ? LivePreferences() : LivePreferences.load(defaults)
        player.silent = testing
        arbiter = SpeechArbiter(interruptPlayback: { [weak self] in self?.interruptPlayback() })
        arbiter.onBusy = { [weak self] in
            guard let self else { return }
            self.speakingKind = self.arbiter.playing
            self.pauseListeningForPlayback()
        }
        arbiter.onIdle = { [weak self] in self?.speakingKind = nil }
        renderer.onFrame = { [weak self] image, stats in
            guard let self else { return }
            self.previewStats = stats
            self.smoothPreview = image ?? (stats.state == "live" ? self.smoothPreview : nil)
        }
        // Views read voice and speech state through this model (phase, microphone status).
        voice.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }.store(in: &subscriptions)
        speech.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }.store(in: &subscriptions)
        observeCamera()
    }
    deinit {
        for task in [operation,pump,monitor,poller,question,previewDeadline,connectionProbe,holdTask,serverSpeechTask,languageTask,memoryRefresh] { task?.cancel() }
    }
    private func observeCamera() { cameraSubscription = camera.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() } }
    private func current(_ g: UUID, _ e: UUID) -> Bool { g == generation && e == epoch && isLive }

    // MARK: - Preferences (every setting controls real behaviour)
    func update(_ change: (inout LivePreferences) -> Void) {
        let before = prefs
        var next = prefs; change(&next)
        guard next != before else { return }
        prefs = next
        if !fixture { next.save(defaults) }
        if !next.alertsOn && before.alertsOn { banner = nil }
        if !next.voiceAnswers && before.voiceAnswers { arbiter.cancel { $0.kind == .answer || $0.kind == .notice } }
        if next.handsFree != before.handsFree {
            resetListening(); micFault = nil; questionFailures = 0
            if !processing && voice.canCancel && !next.handsFree { voice.cancel() }
        }
        speech.rate = Float(next.speechRate); speech.voiceIdentifier = next.voiceIdentifier
        if isLive && (next.lowPower != before.lowPower || next.camera != before.camera) { reconfigureCamera() }
        if next.lowPower != before.lowPower || next.showCamera != before.showCamera { applyPreviewSetting() }
    }
    func setHandsFree(_ on: Bool) { update { $0.handsFree = on } }
    func binding<T>(_ path: WritableKeyPath<LivePreferences, T>) -> Binding<T> {
        Binding(get: { [unowned self] in self.prefs[keyPath: path] }, set: { [unowned self] value in self.update { $0[keyPath: path] = value } })
    }
    nonisolated static func readyText(_ language: String) -> String { NoticeKey.ready.text(UILanguage(rawValue: language) ?? .en) }

    // MARK: - Connection and pairing
    func check() {
        guard !isLive, !busy, !isPaired else { return }
        do {
            let origin = try BackendURLValidation.validate(address)
            api = NativeAPI(origin: origin, transport: transport);address = origin.absoluteString
            defaults.set(address, forKey: "nativeBackendOrigin")
        } catch { message = "Enter an HTTPS origin: host and optional port, without a path or credentials.";state = .error;return }
        guard let api else { return }; state = .checking;message = "Checking HTTP liveness; AI readiness is separate."
        let g = generation
        operation = Task {
            do { try await api.health();guard g == generation else { return };backendReachable = true;state = .ready;message = text.reachable }
            catch { if g == generation { fail(error) } }
        }
    }
    func testPairedConnection() {
        guard let api else { return }
        connectionProbe?.cancel();backendReachable = nil
        let g = generation
        connectionProbe = Task {
            do { try await api.health();guard g == generation else { return };backendReachable = true }
            catch { if g == generation, !Task.isCancelled { backendReachable = false;lastError = (error as? NativeAPIError)?.localizedDescription ?? "Connection test failed." } }
        }
    }
    func pair() {
        guard state == .ready || state == .error, !isPaired, let api else { return }
        guard (try? BackendURLValidation.validate(address)) == api.origin else { state = .error;message = "Test the current server address before pairing.";return }
        guard NativeAPI.validCode(code) else { message = NativeAPIError.invalidCode.localizedDescription;return }
        let submitted = code;code = "";state = .pairing;message = text.pairing;let g = generation
        operation = Task {
            do { let value = try await api.pair(submitted);guard g == generation else { return };grant = value;state = .paired;message = text.paired }
            catch { if g == generation { fail(error) } }
        }
    }

    // MARK: - Start / stop
    func start() {
        guard !isLive, !busy, consent, let api, let grant, !cleanupPending else { return }
        generation = UUID();let g = generation;state = .starting;message = "Requesting permissions. No frames sent yet.";stopReason = nil
        operation = Task {
            // Camera-only Live never asks for the microphone; a denial only disables voice.
            if micEnabled {
                micPermission = .requesting
                let allowed = await requestMicrophone()
                guard g == generation, !Task.isCancelled else { return }
                micPermission = allowed ? .granted : .denied
                voice.refreshPermission()
            }
            guard g == generation, !Task.isCancelled else { return }
            makeCamera(); camera.start()
            for _ in 0..<100 {
                if camera.status == .running || fixture { break }
                if [.denied,.restricted,.failed,.unavailable,.simulator].contains(camera.status) { break }
                try? await Task.sleep(for: .milliseconds(100));if g != generation || Task.isCancelled { return }
            }
            guard camera.status == .running || fixture else {
                let reason = camera.statusMessage;camera.stop();state = .paired;message = reason;lastError = reason
                announceAfterStop(ClientNotice.camera_unavailable.text(language))
                return
            }
            do {
                let value = try await api.start(grant: grant.token, language: prefs.language.rawValue)
                guard g == generation, !Task.isCancelled else { try? await api.end(grant: grant.token);return }
                resetRunState()
                state = .live;startedAt = Date();endedAt = nil
                message = !micEnabled ? "Live with the camera only. Microphone off — turn it on to ask by voice."
                    : micPermission == .denied ? Self.micDeniedText
                    : handsFree ? "Live. Just speak your question — no buttons needed." : "Live. Use Ask to record a question."
                UIDevice.current.beginGeneratingDeviceOrientationNotifications()
                UIApplication.shared.isIdleTimerDisabled = true
                motion.start(); applyPreviewSetting()
                await beginSession(api: api, session: value, run: g)
            } catch {
                guard g == generation else { return }
                camera.stop()
                // A revoked/expired grant (e.g. backend restart) must lead to re-pairing, not retries.
                if case NativeAPIError.http(401) = error { expire() } else { fail(error) }
            }
        }
    }
    private func resetRunState() {
        sent = 0;acknowledged = 0;processed = 0;rejected = 0;stored = 0;dropped = 0;captured = 0;counts = Counts();previewFrames = 0;uploadedBytes = 0
        lastError = nil;answer = nil;turns = [];warningLog = [];lastSequence = nil;lastObservedSequence = nil;analysisTimes = []
        awareness = nil;awarenessAt = nil;quality = nil;currentAt = nil;storedAt = nil;banner = nil;held = [];limited = LimitedRecord()
        saidBattery = false;saidMicFault = nil;announcedReady = false;questionFailures = 0;micFailures = 0;micFault = nil
        networkFailures = 0;analysisFailures = 0;analysedOnce = false;connectionLost = false;detailLeft = 0;notice = nil
        historicalFrame = nil;voiceTiming = nil;timings = nil;roundTrip = nil;testResult = nil;lastRenewal = nil;wireSequence = 0
    }
    /// Session-scoped tasks: the frame pump, the 200 ms monitor and the slower status/memory poller.
    private func beginSession(api: NativeAPI, session value: NativeSession, run g: UUID) async {
        epoch = UUID();let e = epoch
        session = value
        if let status = try? await api.status(session: value), current(g, e) {
            sessionStatus = status;wireSequence = max(wireSequence, status.last_sequence ?? 0)
        }
        guard current(g, e) else { return }
        beginPump(api: api, session: value, run: g, epoch: e)
        beginMonitor(run: g, epoch: e)
        beginPolling(api: api, session: value, run: g, epoch: e)
    }
    private func makeCamera() {
        cameraEpoch += 1
        camera = cameraFactory(NativeCameraConfiguration(maxDimension: 960, minimumInterval: 0.3, lowPower: prefs.lowPower, front: prefs.camera == .front))
        observeCamera()
    }
    /// Low Power Mode or camera choice changed during Live: restart only the camera; session and memory continue.
    private func reconfigureCamera() {
        camera.setPreview(nil);camera.stop();makeCamera();camera.start();applyPreviewSetting()
    }
    private func applyPreviewSetting() {
        let on = isLive && prefs.showCamera && !prefs.lowPower
        renderer.setEnabled(on)
        camera.setPreview(on ? renderer : nil)
        if !on { smoothPreview = nil }
    }

    /// Stop Live from a button: the descending tone says the camera and microphone are off.
    func stopLive() {
        let wasLive = isLive || busy
        stop()
        if wasLive { player.play(.stop) }
    }
    /// The screen locked or the app left the foreground: stop and delete rather than pretend to be live.
    func stopForBackground() {
        guard isLive || busy else { return }
        stop();stopReason = text.stoppedHidden;message = text.stoppedHidden
    }
    func stop(disconnect: Bool = false) {
        generation = UUID();epoch = UUID()
        for task in [operation,pump,monitor,poller,question,previewDeadline,connectionProbe,holdTask,serverSpeechTask,languageTask,memoryRefresh] { task?.cancel() }
        pump = nil;monitor = nil;poller = nil;question = nil;processing = false;resetListening()
        arbiter.clear();interruptPlayback();speakingKind = nil
        micFault = nil;micFailures = 0;questionFailures = 0;announcedReady = false;audioWasBusy = false;audioEndedAt = nil;micGeneration = UUID()
        if micPermission == .requesting { micPermission = .unknown }
        renderer.setEnabled(false);camera.setPreview(nil);camera.setDetail(nil)
        camera.stop();voice.leave();speech.stop();motion.stop()
        preview = nil;previewAt = nil;smoothPreview = nil;privacyStatus = "Capture stopped — preview cleared";privacy = nil
        UIDevice.current.endGeneratingDeviceOrientationNotifications()
        UIApplication.shared.isIdleTimerDisabled = false
        if startedAt != nil { endedAt = Date() }
        session = nil;sessionStatus = nil;runtime = nil;frames = [];events = [];questions = [];answer = nil;turns = [];memoryStatus = nil
        historicalFrame = nil;lastAckAt = nil;banner = nil;held = [];awareness = nil;connectionLost = false;switchingLanguage = nil
        hearing = false;manualCapture = false;preparingSpeech = false
        state = disconnect ? .disconnected : .stopped
        consent = false;code = ""
        if let api, let grant {
            pendingCleanup = (api, grant.token, disconnect);cleanupPending = true
            message = "Devices stopped; deleting this session…"
            Task { await cleanup(disconnect: disconnect) }
        }
        if disconnect { grant = nil }
    }
    func cleanup(disconnect: Bool = false) async {
        guard !cleanupRunning, let (api, token, shouldDisconnect) = pendingCleanup else { return }
        cleanupRunning = true
        defer { cleanupRunning = false }
        do {
            try await api.end(grant: token, disconnect: shouldDisconnect)
            pendingCleanup = nil;cleanupPending = false
            if state == .stopped || state == .disconnected {
                message = stopReason.map { "\($0) This session and its evidence were deleted." } ?? "Stopped. This session and its evidence were deleted."
            }
        } catch {
            if case NativeAPIError.http(401) = error {
                pendingCleanup = nil;cleanupPending = false;grant = nil;state = .expired
                message = "Backend authorization expired. Re-pair; prior evidence is bounded by server retention."
            } else { message = "Capture stopped. Server deletion is unconfirmed; retry cleanup when connected. Server expiry still applies." }
        }
    }
    private func expire() { stop();state = .expired;message = "Session authorization expired. Re-pair or start a new consented session.";stopReason = message }
    private func fail(_ error: Error) {
        if error is CancellationError { return }
        state = .error;message = (error as? NativeAPIError)?.localizedDescription ?? "Operation failed. Check permissions, Wi-Fi and server configuration."
        lastError = message
    }
    /// A capture problem ended Live: stop, keep the reason visible and say it with the phone's own voice.
    private func fatal(_ reason: String, spoken: String) {
        stop();message = reason;lastError = reason;stopReason = reason
        announceAfterStop(spoken)
    }
    /// Expired, unauthorized or full session while the user still wants Live: replace it, as the web does. A second
    /// failure within 30 s (or an expired pairing) requires an explicit Start or re-pairing.
    private func renewSession() {
        guard isLive, let api, let grant else { expire(); return }
        if let last = lastRenewal, Date().timeIntervalSince(last) < 30 { expire(); return }
        lastRenewal = Date()
        epoch = UUID()
        for task in [pump,monitor,poller,question,memoryRefresh] { task?.cancel() }
        processing = false;resetListening();arbiter.cancel { $0.kind != .urgent }
        session = nil;frames = [];events = [];questions = [];awareness = nil;currentAt = nil;storedAt = nil;historicalFrame = nil
        preview = nil;previewAt = nil;renderer.setServer(boxes: nil)
        message = "Replacing the expired or full session; prior evidence will be deleted."
        let g = generation
        operation = Task {
            do {
                let value = try await api.start(grant: grant.token, language: prefs.language.rawValue)
                guard g == generation, isLive else { return }
                await beginSession(api: api, session: value, run: g)
                message = "Live session replaced. Earlier evidence was deleted."
            } catch {
                guard g == generation else { return }
                if case NativeAPIError.http(401) = error { expire() } else { fatal("Session replacement failed. Press Start Camera again.", spoken: NoticeKey.camera_stopped.text(language)) }
            }
        }
    }

    // MARK: - Frame pump: one upload in flight, newest pixels only, never a backlog
    private func beginPump(api: NativeAPI, session: NativeSession, run g: UUID, epoch e: UUID) {
        pump = Task {
            var attempted: (Int, UInt64)?
            var lastUploadSlow = false
            while !Task.isCancelled && current(g, e) {
                let started = Date()
                var busyDrop = false
                if let frame = camera.frameSource.latestStreamingFrame, attempted.map({ $0 != (cameraEpoch, frame.sequence) }) ?? true,
                   Date().timeIntervalSince(frame.image.receivedAt) < 2 {
                    if let old = attempted, old.0 == cameraEpoch, frame.sequence > old.1 + 1, lastUploadSlow { dropped += Int(frame.sequence - old.1 - 1) }
                    attempted = (cameraEpoch, frame.sequence)
                    let wire = max(frame.sequence, wireSequence + 1);wireSequence = wire
                    let detail = detailLeft > 0
                    sent += 1;uploadedBytes += frame.image.jpegData.count
                    let reading = motion.reading()
                    let uploadStart = Date()
                    do {
                        let ack = try await api.upload(frame: frame, session: session, sequence: wire, facing: facingForward ? "forward" : "unknown",
                                                       pitch: reading.pitch, moving: reading.moving, timeout: analysedOnce ? 6 : 120)
                        guard current(g, e), !Task.isCancelled else { return }
                        handle(ack, frame: frame, detail: detail, roundTrip: Date().timeIntervalSince(uploadStart))
                    } catch {
                        guard current(g, e), !Task.isCancelled else { return }
                        preview = nil;previewAt = nil;privacyStatus = "Preview hidden after processing failure"
                        renderer.setServer(boxes: nil)
                        lastError = (error as? NativeAPIError)?.localizedDescription ?? "Frame processing failed."
                        switch error as? NativeAPIError {
                        case .http(401), .http(403): renewSession(); return
                        case .http(429): counts.busy += 1;dropped += 1;busyDrop = true;lastReason = "Backend busy: dropped sample; next sample uses new pixels"
                        case .http(503), .invalidResponse:
                            analysisFailures += 1
                            if analysisFailures < 3 { counts.failed += 1;dropped += 1;lastReason = "Backend could not analyse one sample (\(analysisFailures)/3); continuing with new pixels" }
                            else { fatal("The computer could not analyse camera images three times in a row. Check the backend, then start again.", spoken: NoticeKey.camera_stopped.text(language)); return }
                        case .connection:
                            networkFailures += 1
                            if networkFailures < 8 {
                                counts.network += 1;dropped += 1;connectionLost = true;state = .reconnecting
                                lastReason = "Connection to the laptop lost; retrying with new pixels"
                                if Date().timeIntervalSince(uploadStart) >= 5.5 { counts.timeout += 1 }
                            } else {
                                fatal("Connection to the laptop was lost. Check that the phone and computer are on the same Wi-Fi and the computer is awake, then press Start again.",
                                      spoken: ClientNotice.connection_lost.text(language)); return
                            }
                        case .http(409): fatal("Sequence conflict. Use this session with one sender only; start again for a fresh session.", spoken: NoticeKey.camera_stopped.text(language)); return
                        case .http(422): fatal("Sampling time rejected. Check the iPhone date and time settings, then start explicitly.", spoken: NoticeKey.camera_stopped.text(language)); return
                        case .tls: fatal(NativeAPIError.tls.localizedDescription, spoken: ClientNotice.connection_lost.text(language)); return
                        default: fatal("Frame upload failed or timed out. Check the backend, then start explicitly.", spoken: NoticeKey.camera_stopped.text(language)); return
                        }
                    }
                    lastUploadSlow = Date().timeIntervalSince(uploadStart) > sampleInterval
                }
                // Paced from the START of the sample; after a busy sample the full interval; while offline every 2 s.
                let wait = connectionLost ? 2.0 : busyDrop ? sampleInterval : max(0.05, sampleInterval - Date().timeIntervalSince(started))
                try? await Task.sleep(for: .seconds(wait))
            }
        }
    }
    private func handle(_ ack: NativeFrameAck, frame: StreamingFrame, detail: Bool, roundTrip trip: Double) {
        analysisFailures = 0;analysedOnce = true
        if networkFailures > 0 || connectionLost { networkFailures = 0;connectionLost = false;if state == .reconnecting { state = .live } }
        acknowledged += 1;processed += 1;lastSequence = ack.sequence;roundTrip = trip;lastAckAt = Date()
        analysisTimes = analysisTimes.filter { Date().timeIntervalSince($0) < 5 } + [Date()]
        let sampled = ack.sampled_at.flatMap(NativeAPI.date) ?? frame.image.receivedAt
        let ready = ack.current_ready ?? ack.stored
        quality = ack.quality
        if ack.stored { stored += 1;storedAt = sampled } else { rejected += 1 }
        if ready { currentAt = sampled }
        let reason = ack.stored ? "stored" : (ack.reason ?? "not selected")
        if detail { detailLeft -= 1;counts.detail += 1 }
        if ack.detail_wanted == true && !detail { detailLeft = 3 }
        camera.setDetail(detailLeft > 0 ? 1280 : nil)
        if !ack.stored && ["duplicate","interval","unchanged_scene"].contains(reason) { counts.skipped += 1 }
        if let q = ack.quality, !q.usable, q.issue != "dark" { counts.degraded += 1 }
        counts.issue(ack.quality?.issue)
        if Date().timeIntervalSince(frame.image.receivedAt) > 3 { counts.stale += 1 }
        lastReason = ack.stored ? "Stored frame \(ack.id.map(String.init) ?? "?")" : ready ? "Current view ready; memory skipped \(reason) sample" : "Sample rejected: \(reason)"
        privacy = ack.privacy
        renderer.setServer(boxes: ack.privacy?.status == "redacted" ? (ack.privacy?.boxes ?? []) : nil, jpeg: frame.image.jpegData)
        // Only a server-redacted preview is ever shown; a failed privacy check clears it (no stale image).
        preview = NativePreview.decode(ack);previewAt = frame.image.receivedAt
        if !previewFresh { preview = nil }
        if preview != nil { previewFrames += 1;expirePreview(sampledAt: frame.image.receivedAt) }
        privacyStatus = ack.privacy?.status == "redacted" ? (preview != nil ? "Server privacy applied" : "No fresh verified preview — hidden")
            : "Privacy unavailable — preview hidden"
        timings = ack.timings_ms
        if let a = ack.awareness, ["active","unavailable"].contains(a.status) {
            awareness = a;awarenessAt = sampled
            onAwareness(a, capturedAt: sampled)
        }
    }
    private func expirePreview(sampledAt: Date) {
        previewDeadline?.cancel()
        let remaining = max(0, 3 - Date().timeIntervalSince(sampledAt)), g = generation
        previewDeadline = Task {
            do { try await Task.sleep(for: .seconds(remaining)) } catch { return }
            guard g == generation, previewAt == sampledAt else { return }
            preview = nil;privacyStatus = "No fresh verified preview — hidden"
        }
    }

    // MARK: - Monitor: expiry, camera health, orientation, notices and the hands-free loop (every 200 ms)
    private func beginMonitor(run g: UUID, epoch e: UUID) {
        monitor = Task {
            while !Task.isCancelled && current(g, e) {
                tick(Date())
                guard current(g, e) else { return }
                try? await Task.sleep(for: .milliseconds(200))
            }
        }
    }
    private func tick(_ now: Date) {
        if let expires = session.flatMap({ NativeAPI.date($0.expires_at) }), expires <= now { renewSession();return }
        if !previewFresh && preview != nil { preview = nil;privacyStatus = "No fresh verified preview — hidden" }
        if let sample = camera.frameSource.latestStreamingFrame, sample.sequence != lastObservedSequence {
            if let old = lastObservedSequence, sample.sequence > old { captured += Int(sample.sequence-old) } else { captured += 1 }
            lastObservedSequence = sample.sequence;resolution = "\(sample.image.width) × \(sample.image.height)"
        }
        if [.interrupted,.failed,.denied,.restricted].contains(camera.status) {
            fatal("Camera interrupted. Session stopped; start explicitly after recovery.", spoken: NoticeKey.camera_stopped.text(language));return
        }
        // Upright JPEG pixels in every orientation (the front camera's landscape angles are mirrored).
        let front = prefs.camera == .front
        switch UIDevice.current.orientation {
        case .portrait: camera.orient(90)
        case .portraitUpsideDown: camera.orient(270)
        case .landscapeLeft: camera.orient(front ? 180 : 0)
        case .landscapeRight: camera.orient(front ? 0 : 180)
        default: break
        }
        motionReading = motion.reading()
        speakingKind = arbiter.playing
        if audioBusy { audioWasBusy = true } else if audioWasBusy { audioWasBusy = false;audioEndedAt = now;cueOnOpen = true }
        if let banner, now.timeIntervalSince(banner.at) > LiveRules.bannerLifetime { self.banner = nil }
        if let power = runtime?.power, power.on_battery == true, !saidBattery { saidBattery = true;sayNotice(.on_battery) }
        if let fault = micFault, saidMicFault != fault { saidMicFault = fault;sayNotice(.mic_unavailable) }
        limitedTick(now)
        driveListening(now)
    }
    /// Degraded perception is announced, never silently treated as "no obstacle" (web limitedReason).
    var limitedReason: String? {
        guard isLive else { return nil }
        if connectionLost { return "offline" }
        guard prefs.alertsOn else { return nil }
        let now = Date()
        if let a = awareness {
            if let reason = a.limited { return reason }
            if a.status == "unavailable", !["dark","blur","motion_blur","close_surface"].contains(a.reason ?? "") { return a.reason ?? "unknown" }
            if let at = awarenessAt, now.timeIntervalSince(at) > LiveRules.stall { return "stalled" }
            return nil
        }
        if let startedAt, now.timeIntervalSince(startedAt) > 8 { return "stalled" }
        return nil
    }
    private func limitedTick(_ now: Date) {
        let reason = limitedReason
        let free = !arbiter.busy && !processing && !hearing && !manualCapture
        let speakable = reason == nil || reason == "offline" || LimitedNotice.noticeFor[reason!] != nil
        guard let action = LimitedNotice.step(&limited, reason: reason, now: now, canSpeak: free && speakable) else { return }
        switch action {
        case .connectionLost:
            // The computer is unreachable: its voice cannot be used and warnings cannot arrive. Said by the phone.
            haptic(.error);sayClient(.connection_lost, tone: true)
        case .connectionRestored: sayClient(.connection_restored)
        case .restored: sayNotice(.restored, alert: true)
        case .notice(let reason): if let key = LimitedNotice.noticeFor[reason] { sayNotice(key, alert: true, tone: prefs.voiceAlerts) }
        }
    }

    // MARK: - Obstacle warnings
    private func onAwareness(_ a: NativeAwareness, capturedAt: Date?) {
        let alerts = a.alerts
        guard !alerts.isEmpty else { return }
        let age = capturedAt.map { " \(Int(Date().timeIntervalSince($0) * 1000)) ms after capture" } ?? ""
        for alert in alerts { log(alert.text, "#\(alert.id) received\(age)\(prefs.alertsOn ? "" : " · alerts off: not announced")") }
        guard prefs.alertsOn else { return }
        let joined = alerts.map(\.text).joined(separator: " ")
        banner = Banner(text: joined, language: alerts.first?.language, at: Date())
        haptic(.warning)
        let speaking = hearing || manualCapture
        // Web: the warning tone sounds at once, even while the user is talking (the spoken warning waits).
        let tonePlayed = speaking && player.playDuringRecording(.warning)
        if !prefs.voiceAlerts {
            announce(joined)
            if speaking { alerts.forEach { log($0.text, tonePlayed ? "tone only (you were speaking)" : "vibration only (you were speaking)") }; return }
            arbiter.say(SpeechItem(kind: .warning, text: "tone \(alerts[0].id)", play: whenAudioFree { [weak self] done in
                self?.player.play(.warning) { done($0 ? .spoken : .failed) } ?? done(.skipped)
            }, repeatable: true))
            alerts.forEach { log($0.text, "tone only (speech off)") }
            return
        }
        if hearing || manualCapture {
            // Never talk over the user's question: ordinary warnings wait until it has been sent (then they are spoken
            // while the answer is prepared); an urgent one interrupts after `urgentHold`.
            held = Array((held + alerts.map { Held(alert: $0, at: Date(), capturedAt: capturedAt, toned: tonePlayed) }).suffix(3))
            if alerts.contains(where: LiveRules.urgent) {
                holdTask?.cancel()
                holdTask = Task { [weak self] in
                    try? await Task.sleep(for: .seconds(LiveRules.urgentHold))
                    guard !Task.isCancelled else { return }
                    self?.releaseHeld(interrupted: true)
                }
            }
            return
        }
        for (index, alert) in alerts.enumerated() { sayWarning(alert, tone: index == 0, capturedAt: capturedAt) }
    }
    private func sayWarning(_ alert: NativeAlert, tone: Bool, at: Date? = nil, capturedAt: Date? = nil) {
        guard isLive else { return }
        var started: Date?
        arbiter.say(SpeechItem(kind: LiveRules.urgent(alert) ? .urgent : .warning, text: alert.text, play: whenAudioFree { [weak self] done in
            guard let self else { return done(.skipped) }
            let epoch = self.playbackEpoch
            let speakIt = { started = Date();self.speak(alert.text, language: alert.language, server: .alert(alert.id), alert: true, done: done) }
            if tone { self.player.play(.warning) { _ in epoch == self.playbackEpoch ? speakIt() : done(.interrupted) } } else { speakIt() }
        }, onDone: { [weak self] outcome in
            let latency = (capturedAt.flatMap { c in started.map { " · speech began \(Int($0.timeIntervalSince(c) * 1000)) ms after capture" } }) ?? ""
            self?.log(alert.text, "#\(alert.id) " + (outcome == .dropped ? "not spoken: obsolete or cancelled" : outcome == .repeat ? "not repeated" : outcome.rawValue + (outcome == .spoken ? latency : "")))
        }, at: at, repeatable: true))
    }
    /// Releases warnings held during the user's question. `interrupted`: an urgent one cut the question short.
    private func releaseHeld(interrupted: Bool) {
        holdTask?.cancel();holdTask = nil
        let items = held;held = []
        guard !items.isEmpty else { return }
        if interrupted { notice = text.warningInterrupted;discardRecording() }
        for (index, item) in items.enumerated() { sayWarning(item.alert, tone: index == 0 && !item.toned, at: item.at, capturedAt: item.capturedAt) }
    }

    // MARK: - Speech output (one voice at a time; tones and Piper fallback share the audio lease)
    /// Fixed spoken notice by key. With the app voice off it goes to VoiceOver instead.
    func sayNotice(_ key: NoticeKey, alert: Bool = false, allowStopped: Bool = false, repeatable: Bool = false, tone: Bool = false,
                   onDone: (@MainActor (SpeechOutcome) -> Void)? = nil) {
        guard isLive || allowStopped, switchingLanguage == nil else { return }
        let language = prefs.language, words = key.text(language)
        guard alert ? prefs.voiceAlerts : prefs.voiceAnswers else { announce(words);onDone?(.spoken);return }
        arbiter.say(SpeechItem(kind: .notice, text: words, play: whenAudioFree { [weak self] done in
            guard let self else { return done(.skipped) }
            let epoch = self.playbackEpoch
            let speakIt = { self.speak(words, language: language.rawValue, server: .phrase(key.rawValue), done: done) }
            if tone { self.player.play(.warning) { _ in epoch == self.playbackEpoch ? speakIt() : done(.interrupted) } } else { speakIt() }
        }, onDone: { [weak self] outcome in self?.log(words, outcome.rawValue);onDone?(outcome) }, repeatable: repeatable))
    }
    /// A notice only the phone can say (no network needed): local voice, else VoiceOver.
    private func sayClient(_ notice: ClientNotice, tone: Bool = false) {
        let language = prefs.language, words = notice.text(language)
        guard prefs.voiceAlerts, speech.hasVoice(language.answerLanguage) else { announce(words);return }
        arbiter.say(SpeechItem(kind: .notice, text: words, play: whenAudioFree { [weak self] done in
            guard let self else { return done(.skipped) }
            if tone { self.player.play(.warning) { _ in self.speak(words, language: language.rawValue, server: nil, done: done) } }
            else { self.speak(words, language: language.rawValue, server: nil, done: done) }
        }, onDone: { [weak self] outcome in self?.log(words, outcome.rawValue) }))
    }
    /// After Live ended by itself, the reason is spoken once by the phone (the arbiter has been cleared).
    private func announceAfterStop(_ words: String) {
        guard prefs.voiceAlerts, speech.hasVoice(prefs.language.answerLanguage) else { announce(words);return }
        speech.say(words, language: prefs.language.answerLanguage) { _ in }
    }
    /// Plays an item once the microphone is released (half-duplex: the app never records its own audio).
    private func whenAudioFree(_ body: @escaping @MainActor (@escaping @MainActor (SpeechOutcome) -> Void) -> Void)
        -> @MainActor (@escaping @MainActor (SpeechOutcome) -> Void) -> Void {
        { [weak self] done in
            Task { @MainActor [weak self] in
                guard let self else { return done(.skipped) }
                self.pauseListeningForPlayback()
                for _ in 0..<60 where [.starting,.recording,.stopping,.cleaning].contains(self.voice.state) { try? await Task.sleep(for: .milliseconds(20)) }
                body(done)
            }
        }
    }
    private func interruptPlayback() {
        playbackEpoch += 1
        serverSpeechTask?.cancel();serverSpeechTask = nil;preparingSpeech = false
        speech.stop();player.stop()
    }
    /// iOS voice when installed (AVSpeechSynthesizer); otherwise the computer's offline voice when provisioned.
    private func speak(_ words: String, language: String?, server: ServerSpeech?, alert: Bool = false, answer: Bool = false,
                       done: @escaping @MainActor (SpeechOutcome) -> Void) {
        let lang = AnswerLanguage.detected(language) ?? prefs.language.answerLanguage
        // The laptop's natural voice, when chosen, for everything the laptop can say: answers, obstacle warnings
        // (already being made since the alert was created; the warning tone plays first) and server notices.
        // Phone-only notices (no server text, e.g. connection lost) keep the iOS voice.
        let natural = laptopVoice(lang) && server != nil
        if speech.hasVoice(lang) && !natural {
            speech.rate = Float(prefs.speechRate);speech.voiceIdentifier = prefs.voiceIdentifier
            speech.say(words, language: lang, rateScale: alert ? 1.05 : 1) { result in
                switch result { case .spoken: done(.spoken); case .interrupted: done(.interrupted); case .noVoice: done(.noVoice); case .busy, .failed: done(.failed) }
            }
            return
        }
        guard let server, let api, let session, natural || sessionStatus?.speech_voices?[lang.rawValue] != nil else { done(.noVoice);return }
        preparingSpeech = true
        let epoch = playbackEpoch
        serverSpeechTask = Task { [weak self] in
            guard let self else { return done(.skipped) }
            let data: Data?
            switch server {
            case .audio(let wav): data = wav
            // Warnings and notices must not wait long: 6 s at most (the server normally has them ready).
            case .phrase(let key): data = try? await api.serverSpeech(session: session, phrase: key, natural: natural, timeout: 6)
            case .alert(let id): data = try? await api.serverSpeech(session: session, alertID: id, natural: natural, timeout: 6)
            case .question(let id): data = try? await api.serverSpeech(session: session, questionID: id, natural: natural)
            }
            guard epoch == self.playbackEpoch, !Task.isCancelled else { return done(.interrupted) }
            self.preparingSpeech = false
            guard let data else {
                // The laptop's natural voice was not available in time: Apple's own voice (Enhanced/Premium when
                // installed), never silence for a warning.
                if natural && self.speech.hasVoice(lang) {
                    self.speech.say(words, language: lang, rateScale: alert ? 1.05 : 1) { result in done(result == .spoken ? .spoken : .failed) }
                    return
                }
                return done(.failed)
            }
            self.player.play(wav: data) { done($0 ? .spoken : .failed) }
        }
    }
    func stopSpeaking() { arbiter.cancel { $0.kind == .answer || $0.kind == .notice } }
    /// Repeats the last answer in full (an urgent warning may interrupt it; it then resumes).
    func replay() {
        guard !processing, let last = answer else { return }
        arbiter.cancel { $0.kind == .answer }
        arbiter.say(SpeechItem(kind: .answer, text: last.answer, play: whenAudioFree { [weak self] done in
            self?.speak(last.answer, language: last.language, server: last.question_id.map { .question($0) }, answer: true, done: done) ?? done(.skipped)
        }, group: "replay"))
    }
    func speak() { replay() }
    /// Warning tone and a fixed phrase, so the user can check volume and output before walking.
    func testSound() {
        guard isLive else { return }
        let words = NoticeKey.test.text(language)
        testResult = "Playing the test tone and phrase…"
        arbiter.say(SpeechItem(kind: .notice, text: words, play: whenAudioFree { [weak self] done in
            guard let self else { return done(.skipped) }
            self.player.play(.warning) { _ in self.speak(words, language: self.language.rawValue, server: .phrase("test"), done: done) }
        }, onDone: { [weak self] outcome in
            guard let self else { return }
            self.testResult = outcome == .spoken ? "Test played. Did you hear the tone and “\(words)”? If not, check the volume and output device."
                : outcome == .noVoice ? "No voice is available for this language. Warnings will be shown on screen only."
                : outcome == .repeat ? "The test was just played. Wait a few seconds before testing again."
                : "The test speech did not play. Check the volume, silent mode and output device."
            self.log(words, "test: \(outcome.rawValue)")
        }))
    }
    private func announce(_ words: String) {
        announcement = announcement == words ? words + "\u{00a0}" : words
        if UIAccessibility.isVoiceOverRunning { AccessibilityNotification.Announcement(words).post() }
    }
    private func haptic(_ kind: UINotificationFeedbackGenerator.FeedbackType) { UINotificationFeedbackGenerator().notificationOccurred(kind) }
    private func log(_ words: String, _ outcome: String) { warningLog = Array(([LogEntry(at: Date(), text: words, outcome: outcome)] + warningLog).prefix(12)) }

    // MARK: - Microphone and hands-free conversation
    static let micDeniedText = "Microphone permission denied. The camera keeps streaming. Enable the microphone in iPhone Settings → WorldOutLoud, then turn it on here."
    /// Permission for voice only. Simulator UI fixtures never show a system prompt.
    private func requestMicrophone() async -> Bool {
        #if DEBUG && targetEnvironment(simulator)
        let args = ProcessInfo.processInfo.arguments
        if args.contains("--native-live-test") { return !args.contains("permission-denied") }
        #endif
        return await microphone.request()
    }
    /// Microphone ON/OFF. Never recreates the session or touches the camera or speaker output.
    func setMicrophone(_ on: Bool) {
        guard on != micEnabled else { return }
        micGeneration = UUID();micEnabled = on;micFault = nil;micFailures = 0;questionFailures = 0
        defaults.set(on, forKey: "nativeMicEnabled")
        resetListening();manualCapture = false;releaseHeld(interrupted: false)
        guard on else {
            // Release the device now: an unfinished or unsent recording is discarded and its file deleted.
            // A question already uploading (processing) may finish; its answer follows the speech settings.
            if !processing && voice.canCancel { voice.cancel() }
            if micPermission == .requesting { micPermission = .unknown }
            message = isLive ? "Microphone off. Camera streaming continues; no audio is captured." : "Microphone off. Live will start with the camera only."
            return
        }
        guard isLive else { message = "Microphone on. Voice starts with Live.";return }
        message = "Microphone on. Listening resumes when nothing is playing."
        let g = micGeneration
        micPermission = .requesting
        Task {
            let allowed = await requestMicrophone()
            guard g == micGeneration, micEnabled else { return }
            micPermission = allowed ? .granted : .denied
            voice.refreshPermission()
            if !allowed { message = Self.micDeniedText }
        }
    }
    func toggleMicrophone() { setMicrophone(!micEnabled) }
    /// Retry after a microphone fault (web "Retry microphone").
    func retryMicrophone() {
        micFault = nil;micFailures = 0;questionFailures = 0;resetListening()
        if voice.canCancel { voice.cancel() }
        voice.refreshPermission()
    }
    var micStatus: MicStatus {
        if !micEnabled { return .off }
        switch micPermission {
        case .requesting: return .requesting
        case .denied: return .denied
        default: break
        }
        if micFault != nil { return .unavailable }
        if !isLive { return .ready }
        if processing { return .processing }
        if audioBusy { return .speaking }
        if manualCapture { return .recording }
        if !handsFree { return voice.state == .recording ? .recording : .manual }
        if voice.state == .recording { return hearing ? .hearing : .listening }
        return .resuming
    }
    /// The phase shown and announced (web LiveAssistant `phase`).
    var phase: LivePhase {
        if state == .starting { return .starting }
        if !isLive { return lastError?.lowercased().contains("camera") == true ? .cameraUnavailable : .stopped }
        if switchingLanguage != nil { return .switching }
        if connectionLost { return .offline }
        if let kind = speakingKind ?? arbiter.playing {
            switch kind { case .urgent, .warning: return .warning; case .notice: return .notice; case .answer: return .speaking }
        }
        if preparingSpeech { return .preparing }
        if processing { return .thinking }
        if manualCapture || (!handsFree && voice.state == .recording) { return .recording }
        if !micEnabled { return .micOff }
        if micFault != nil || micPermission == .denied { return .micUnavailable }
        if hearing { return .hearing }
        if voice.state == .recording { return vad.calibrating ? .calibrating : .listening }
        if voice.state == .starting { return .calibrating }
        return handsFree ? .resuming : .paused
    }
    /// Ask / Send question (web tapToAsk). In hands-free mode it switches the open microphone to a manual
    /// recording until pressed again; otherwise it records and sends.
    func tapToAsk() {
        guard isLive, micEnabled, micPermission == .granted, switchingLanguage == nil else { return }
        stopSpeaking()
        if manualCapture {
            manualCapture = false
            if voice.elapsed < 0.4 && voice.state == .recording { notice = text.tooShort;voice.cancel();return }
            autoSubmit = true;voice.stop();return
        }
        guard !processing else { return }
        if voice.state == .recording { manualCapture = true;hearing = false;resetVad();return }
        guard voice.canRecord else { return }
        manualCapture = true;voice.refreshPermission();voice.record()
    }
    func record() {
        guard canRecord, micEnabled, micPermission != .denied else { return }
        speech.stop();voice.refreshPermission();manualCapture = true;voice.record()
    }
    func stopRecording() { manualCapture = false;autoSubmit = true;voice.stop() }
    func cancelRecording() { manualCapture = false;voice.cancel();resetListening() }
    private func pauseListeningForPlayback() {
        guard [.starting,.recording].contains(voice.state) else { return }
        if manualCapture { return }   // a manual question is only cut short by an urgent warning (releaseHeld)
        discardRecording()
    }
    private func discardRecording() {
        manualCapture = false;resetListening()
        if [.starting,.recording,.stopping].contains(voice.state) || voice.state == .stopped && !autoSubmit { voice.cancel() }
    }
    /// Half-duplex automatic conversation, driven by the monitor and the recorder's own metering.
    private func driveListening(_ now: Date) {
        // Web parity: listening continues while the computer is unreachable; a question that cannot be sent fails,
        // is explained out loud and counts toward the three-failure pause (never retried).
        guard isLive, micEnabled, micPermission == .granted, micFault == nil, switchingLanguage == nil else { return }
        switch voice.state {
        case .recording:
            if manualCapture { return }
            guard handsFree, !audioBusy, !processing else { if !manualCapture && (audioBusy || processing) { discardRecording() };return }
            let interval = lastVadTick.map { now.timeIntervalSince($0) } ?? 0.2;lastVadTick = now
            switch vad.process(power: voice.averagePower, interval: min(max(interval, 0.05), 0.5)) {
            case .start:
                hearing = true
                if let api, let session, now.timeIntervalSince(preparedAt) >= 5 { preparedAt = now;Task { try? await api.prepare(session: session) } }
            case .pause:
                // A pause inside the question: the server pins the newest view and pre-encodes it.
                if let api, let session, now.timeIntervalSince(prefetchedAt) >= 1 { prefetchedAt = now;Task { try? await api.prefetch(session: session) } }
            case .end: hearing = false;autoSubmit = true;utteranceEndedAt = now;voice.stop();submitWhenStopped()
            case .discard: hearing = false;message = text.shortSound;notice = text.shortSound;voice.cancel();releaseHeld(interrupted: false)
            case .recycle: voice.cancel()
            case .none: break
            }
        case .stopped:
            if autoSubmit { autoSubmit = false;sendQuestion() } else if !processing { voice.cancel() }
        case .ready:
            guard handsFree, !processing, !audioBusy else { return }
            // Room echo of the spoken answer dies away before the microphone reopens.
            if let ended = audioEndedAt, now.timeIntervalSince(ended) < LiveRules.resumeAfterSpeech { return }
            if !announcedReady {
                announcedReady = true
                // First time the microphone is ready: say out loud that the user can talk (then listen).
                sayNotice(.ready)
                if audioBusy { return }
            }
            openMicrophone()
        case .denied, .restricted:
            micPermission = .denied;message = Self.micDeniedText
        case .interrupted, .failed:
            micFailures += 1;resetListening()
            if micFailures >= 3 { micFault = "Microphone unavailable. Camera continues. Turn the microphone off and on to retry." }
            else { voice.cancel() }
        case .permissionNeeded: voice.refreshPermission()
        default: break
        }
    }
    /// Sends the question as soon as the recorder has finished its file, instead of at the next 200 ms monitor tick
    /// (on average 0.1 s sooner). The monitor's `.stopped` branch remains the fallback; `autoSubmit` sends only once.
    private func submitWhenStopped() {
        let g = micGeneration
        Task { @MainActor [weak self] in
            for _ in 0..<25 {
                guard let self, g == self.micGeneration, self.autoSubmit else { return }
                if self.voice.state == .stopped { self.autoSubmit = false;self.sendQuestion();return }
                try? await Task.sleep(for: .milliseconds(20))
            }
        }
    }
    private func openMicrophone() {
        resetListening()
        let g = micGeneration
        if prefs.cues && cueOnOpen {
            cueOnOpen = false
            player.play(.ready) { [weak self] _ in
                guard let self, g == self.micGeneration, self.isLive, self.micEnabled, self.voice.state == .ready,
                      !self.processing, !(self.arbiter?.busy ?? false), !self.speech.isSpeaking else { return }
                self.voice.record()
            }
            return
        }
        cueOnOpen = false
        voice.record()
    }
    private func resetVad() { vad.reset();lastVadTick = nil }
    private func resetListening() { resetVad();hearing = false;autoSubmit = false }

    // MARK: - Questions and answers
    func sendQuestion() {
        guard isLive, micEnabled, !processing, let api, let session, let recording = voice.recording, voice.state == .stopped else { return }
        processing = true;notice = nil;manualCapture = false
        if prefs.cues { player.play(.sent) }
        releaseHeld(interrupted: false)
        answerGroup += 1;let group = answerGroup, g = generation, e = epoch
        arbiter.cancel { $0.kind == .answer }       // a new question supersedes an earlier answer still playing
        firstPhraseAt = nil;answerReceivedAt = nil;soundStartedAt = nil
        let endedAt = utteranceEndedAt ?? Date();utteranceEndedAt = nil
        let mode = historicalFrame == nil ? "auto" : "historical", frameID = historicalFrame
        let hint = speechHint, expected = AnswerLanguage(rawValue: hint ?? prefs.language.rawValue) ?? .english
        let speechMode = laptopVoice(expected) ? "natural"
            : !speech.hasVoice(expected) && sessionStatus?.speech_voices?[expected.rawValue] != nil ? "piper" : "local"
        question = Task {
            let requestStarted = Date()
            do {
                let url = recording.fileURL
                let audio = try await Task.detached(priority: .userInitiated) { try Data(contentsOf: url) }.value
                try Task.checkCancellation()
                let (value, info) = try await api.askStreaming(audio: audio, session: session, language: hint, mode: mode, frameID: frameID, speech: speechMode, onPhrase: phraseHandler(group: group))
                guard current(g, e), !Task.isCancelled, group == answerGroup else { return }
                answerReceivedAt = Date()
                lastQuestionRoundTrip = Date().timeIntervalSince(requestStarted)
                answer = value;processing = false;voice.cancel();questionFailures = 0;micFailures = 0
                let key = "\(value.question_id.map(String.init) ?? "")|\(value.sampled_at ?? "")|\(value.question)"
                if !turns.contains(where: { $0.id == key }) { turns = Array((turns + [Turn(id: key, answer: value)]).suffix(6)) }
                voiceTiming = VoiceTiming(endSilenceMs: Int(vad.options.endSilence * 1000), requestMs: Int(Date().timeIntervalSince(requestStarted) * 1000),
                                          serverMs: Int(value.total_seconds * 1000), firstPhraseMs: firstPhraseAt.map { Int($0.timeIntervalSince(requestStarted) * 1000) },
                                          speechStartMs: nil, perceivedMs: nil)
                applySoundTiming(endedAt: endedAt)
                message = value.evidence_mode == "historical" ? "Answer from a stored view." : "Answer from the live camera view."
                // Not (fully) delivered sentence by sentence, e.g. a quoted sign or a safety replacement: speak it now.
                if prefs.voiceAnswers && info?.complete != true {
                    sayAnswer(value, server: info?.audio.map { .audio($0) } ?? value.question_id.map { .question($0) }, group: group, endedAt: endedAt)
                } else if !prefs.voiceAnswers { announce(value.answer) }
                runtimeAt = .distantPast;memoryAt = .distantPast
            } catch {
                guard current(g, e), !Task.isCancelled, group == answerGroup else { return }
                processing = false;voice.cancel()
                let (outcome, detail) = Self.outcome(of: error)
                if outcome == .session { renewSession();return }
                let words: String
                switch outcome {
                case .noEvidence: words = detail.isEmpty ? "No fresh camera view after transcription. Hold the camera steady on the scene, then ask again." : detail
                case .busy: words = "Backend busy. Wait for processing to finish, then explicitly send again."
                case .noSpeech: words = "No usable speech was recognized. Record a new question."
                default: words = "Question failed or timed out. The server may still be working; check its status before explicitly sending again."
                }
                lastError = words;message = words
                // Never retried. Repeated failures pause automatic listening instead of looping on private audio.
                if outcome != .noSpeech { questionFailures += 1 }
                if let key = LiveRules.notice(for: outcome, detail: detail), questionFailures < 3 { sayNotice(key) }
                if questionFailures >= 3 {
                    micFault = "Hands-free listening paused after three failed questions. Check the message above, then turn the microphone off and on."
                    saidMicFault = micFault;sayNotice(.listening_paused);questionFailures = 0
                }
            }
        }
    }
    nonisolated static func outcome(of error: Error) -> (AskOutcome, String) {
        let status: Int, detail: String
        if let failure = error as? NativeHTTPFailure { status = failure.status;detail = failure.detail }
        else if case NativeAPIError.http(let code) = error { status = code;detail = "" }
        else { return (.failed, "") }
        switch status {
        case 401, 403: return (.session, detail)
        case 404: return (.noEvidence, detail.range(of: "camera view|camera frame|historical evidence", options: [.regularExpression, .caseInsensitive]) != nil ? detail : "")
        case 422: return (.noSpeech, detail)
        case 429: return (.busy, detail)
        default: return (.failed, detail)
        }
    }
    private func phraseHandler(group: Int) -> @MainActor @Sendable (NativePhrase) -> Void {
        { [weak self] phrase in self?.phrase(phrase, group: group) }
    }
    private func sayAnswer(_ value: NativeAnswer, server: ServerSpeech?, group: Int, endedAt: Date) {
        arbiter.say(SpeechItem(kind: .answer, text: value.answer, play: whenAudioFree { [weak self] done in
            self?.markSpeechStart(endedAt: endedAt)
            self?.speak(value.answer, language: value.language, server: server, answer: true, done: done) ?? done(.skipped)
        }, group: "answer-\(group)"))
    }
    private func phrase(_ phrase: NativePhrase, group: Int) {
        guard group == answerGroup, isLive, prefs.voiceAnswers else { return }
        if firstPhraseAt == nil { firstPhraseAt = Date() }
        let endedAt = utteranceEndedAt ?? Date()
        arbiter.say(SpeechItem(kind: .answer, text: phrase.text, play: whenAudioFree { [weak self] done in
            self?.markSpeechStart(endedAt: endedAt)
            self?.speak(phrase.text, language: phrase.language, server: phrase.audio.map { .audio($0) }, answer: true, done: done) ?? done(.skipped)
        }, group: "answer-\(group)"))
    }
    private func markSpeechStart(endedAt: Date) {
        guard soundStartedAt == nil else { return }
        soundStartedAt = Date();applySoundTiming(endedAt: endedAt)
    }
    private func applySoundTiming(endedAt: Date) {
        guard var timing = voiceTiming, let sound = soundStartedAt, let answered = answerReceivedAt else { return }
        timing.speechStartMs = Int(sound.timeIntervalSince(answered) * 1000)
        timing.perceivedMs = timing.endSilenceMs + Int(sound.timeIntervalSince(endedAt) * 1000)
        voiceTiming = timing
    }
    func cancelQuestion() {
        question?.cancel();question = nil;processing = false;answerGroup += 1
        resetListening();voice.cancel();arbiter.cancel { $0.kind == .answer }
    }

    // MARK: - Language (web selectLanguage: committed only after the backend confirms)
    func selectLanguage(_ value: UILanguage) {
        guard switchingLanguage == nil, value != prefs.language, !busy else { return }
        guard isLive, let api, let session else { update { $0.language = value };return }
        switchingLanguage = value;message = value.text.languageSwitching;lastError = nil
        // Cancel the pending question and old-language answers/notices; queued warnings keep their own language.
        holdTask?.cancel();held = [];answerGroup += 1;discardRecording()
        arbiter.cancel { $0.kind == .answer || $0.kind == .notice }
        if processing { cancelQuestion() }
        let g = generation
        languageTask = Task {
            let confirmed = (try? await api.setLanguage(value.rawValue, session: session)) ?? false
            guard g == generation, isLive else { return }
            if confirmed { update { $0.language = value };message = "\(value.text.languageChanged): \(value.name)" }
            else { lastError = text.languageFailed;message = text.languageFailed }
            switchingLanguage = nil
            sayNotice(.ready, repeatable: true)
        }
    }

    // MARK: - Visual memory (actual stored evidence of this session only)
    func askAbout(frame id: Int) { historicalFrame = id }
    func useCurrentView() { historicalFrame = nil }
    func refreshMemory() async {
        guard let api, let session else { return }
        do {
            let f = try await api.frames(session: session)
            let q = try await api.questions(session: session)
            let e = memoryVisible ? try await api.events(session: session) : nil
            guard self.session?.id == session.id else { return }
            frames = f;questions = q;if let e { events = e }
            memoryAt = Date();memoryStatus = nil
        } catch {
            if self.session?.id == session.id { memoryAt = Date();memoryStatus = "History update delayed: \((error as? NativeAPIError)?.localizedDescription ?? "backend unavailable")" }
        }
    }
    private func refreshSoon() { memoryRefresh?.cancel();memoryRefresh = Task { await refreshMemory() } }
    func frameImage(_ id: Int) async -> UIImage? {
        guard let api, let session, let data = try? await api.frameImage(id, session: session) else { return nil }
        return UIImage(data: data)
    }
    private func beginPolling(api: NativeAPI, session: NativeSession, run g: UUID, epoch e: UUID) {
        poller = Task {
            while !Task.isCancelled && current(g, e) {
                let now = Date()
                // Model placement (Qwen GPU share, Whisper GPU/CPU): at start, every 15 s and after each answer.
                if now.timeIntervalSince(runtimeAt) >= 15 {
                    runtimeAt = now
                    do {
                        let value = try await api.runtime(session: session)
                        if current(g, e) { runtime = value }
                    } catch NativeAPIError.http(401) { if current(g, e) { renewSession() };return } catch {}
                }
                // Stored frames and questions every 5 s; remembered signs only while Memory is open. Sequential reads
                // and never during a question (single backend worker).
                if !processing, now.timeIntervalSince(memoryAt) >= 5, current(g, e) { await refreshMemory() }
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }
}

enum MicPermission: Equatable { case unknown, requesting, granted, denied }

/// Microphone state as shown and announced; never conveyed by colour alone.
enum MicStatus: Equatable {
    case off, requesting, denied, unavailable, ready, listening, hearing, processing, speaking, resuming, manual, recording
    var title: String {
        switch self {
        case .off: return "Microphone off"
        case .requesting: return "Requesting microphone permission"
        case .denied: return "Microphone permission denied"
        case .unavailable: return "Microphone unavailable"
        case .ready: return "Microphone on"
        case .listening: return "Listening — just speak"
        case .hearing: return "Hearing you…"
        case .processing: return "Processing your question"
        case .speaking: return "Microphone paused while speaking"
        case .resuming: return "Listening resumes shortly"
        case .manual: return "Manual — press Ask"
        case .recording: return "Recording — press Send question"
        }
    }
    func title(_ t: LiveText) -> String {
        switch self {
        case .off: return t.micOff
        case .denied, .unavailable: return t.unavailable
        case .listening, .ready: return t.listening
        case .hearing: return t.hearing
        case .processing, .speaking, .resuming: return t.muted
        case .manual: return t.paused
        case .recording, .requesting: return t.recording
        }
    }
    var symbol: String {
        switch self {
        case .off, .denied, .unavailable: return "mic.slash.fill"
        case .processing: return "sparkles"
        case .speaking: return "speaker.wave.2.fill"
        case .hearing, .recording: return "waveform"
        default: return "mic.fill"
        }
    }
}

/// Energy-based voice activity over AVAudioRecorder metering, adapted from the web detector
/// (web/dashboard/src/services/voiceActivity.ts): calibrated noise floor, start/continue hysteresis,
/// a first-pause event (prefetch), minimum speech, trailing silence and a hard utterance cap. Pure and unit-tested.
struct NativeVoiceActivity {
    struct Options {
        var calibration: TimeInterval = 0.6    // initial noise-floor measurement, no triggering
        var start: TimeInterval = 0.2          // voiced time needed to start
        var endSilence: TimeInterval = 1.0     // web 0.8 s; metering is smoothed over 200 ms ticks
        var minSpeech: TimeInterval = 0.4      // shorter voiced totals are discarded (clicks, coughs); never uploaded
        var maxUtterance: TimeInterval = 25    // the utterance is submitted when reached
        var idleRecycle: TimeInterval = 12     // no speech: discard and reopen the recording to bound the file
        var pause: TimeInterval = 0.2          // first silence inside an utterance (web 0.24 s): lets the server start early
        var minLevel = 0.01                    // ~-40 dBFS absolute floor
        var startRatio = 3.0
        var continueRatio = 1.8
    }
    enum Event: Equatable { case none, start, pause, end, discard, recycle }
    let options: Options
    private(set) var noiseFloor: Double?
    private(set) var speaking = false
    private(set) var level = 0.0
    private var calibrated: TimeInterval = 0
    private var calibration: [Double] = []
    private var recent: [Bool] = []
    private var elapsed: TimeInterval = 0
    private var voiced: TimeInterval = 0
    private var silence: TimeInterval = 0
    private var utterance: TimeInterval = 0
    private var pauseSent = false
    init(options: Options = Options()) { self.options = options }
    var calibrating: Bool { calibrated < options.calibration }
    var startThreshold: Double { max(options.minLevel, (noiseFloor ?? 0) * options.startRatio) }
    var continueThreshold: Double { max(options.minLevel * 0.7, (noiseFloor ?? 0) * options.continueRatio) }
    /// New recording: drop the partial utterance, keep the learned noise floor.
    mutating func reset() { speaking = false;recent = [];elapsed = 0;voiced = 0;silence = 0;utterance = 0;pauseSent = false }
    mutating func process(power: Float?, interval: TimeInterval) -> Event {
        level = power.map { pow(10, Double($0) / 20) } ?? 0
        elapsed += interval
        if calibrated < options.calibration {
            calibrated += interval;calibration.append(level)
            noiseFloor = calibration.sorted()[calibration.count / 2]
            return .none
        }
        guard speaking else {
            recent.append(level >= startThreshold);if recent.count > 3 { recent.removeFirst() }
            if Double(recent.filter { $0 }.count) * interval >= options.start {
                speaking = true;voiced = Double(recent.filter { $0 }.count) * interval;utterance = voiced;silence = 0;recent = [];pauseSent = false
                return .start
            }
            if let floor = noiseFloor { noiseFloor = level < floor ? floor * 0.9 + level * 0.1 : floor * 0.995 + level * 0.005 }
            return elapsed >= options.idleRecycle ? .recycle : .none
        }
        utterance += interval
        // Speech resumed: the next pause is reported again (web voiceActivity.ts). Measured 2026-11-26: with only the
        // first pause reported, "Hey, … what is in front of me?" pinned a view that was > 3 s old by the time the
        // question arrived, so Qwen encoded a new frame (+0.8-1.2 s) — docs/evaluation/PERFORMANCE.md §10.
        if level >= continueThreshold { voiced += interval;silence = 0;pauseSent = false } else { silence += interval }
        if silence >= options.endSilence || utterance >= options.maxUtterance {
            let enough = voiced >= options.minSpeech
            reset()
            return enough ? .end : .discard
        }
        if silence >= options.pause && !pauseSent && voiced >= options.minSpeech { pauseSent = true;return .pause }
        return .none
    }
}
