@preconcurrency import AVFoundation
import Combine
import Foundation

enum AnswerLanguage: String, CaseIterable, Identifiable {
    case english = "en", french = "fr", arabic = "ar"
    var id: String { rawValue }
    var title: String {
        switch self { case .english: "English"; case .french: "Français"; case .arabic: "العربية" }
    }
    static func detected(_ code: String?) -> AnswerLanguage? {
        guard let code else { return nil }
        return Self(rawValue: code.lowercased().replacingOccurrences(of: "_", with: "-").components(separatedBy: "-")[0])
    }
}

enum SpeechEvent { case finished, interrupted }
/// Voice picker value for the laptop's natural voice for answers, warnings and notices (Kokoro: English, French;
/// Arabic and phone-only notices keep the iOS voice).
enum LiveVoiceChoice { static let laptop = "laptop-natural" }
enum AnswerSpeechError: Error { case unavailable, busy, session }

@MainActor
protocol AnswerSpeechDriving: AnyObject, Sendable {
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws
    func stop()
}

/// Owns playback state without retaining the answer or a recording. No automatic start/resume.
@MainActor
final class AnswerSpeechService: ObservableObject {
    @Published private(set) var isSpeaking = false
    @Published private(set) var message = "Ready to speak."
    var rate: Float = 0.5
    var voiceIdentifier = ""
    private let driver: any AnswerSpeechDriving
    private var generation = 0
    init(driver: (any AnswerSpeechDriving)? = nil) { self.driver = driver ?? Self.defaultDriver() }

    deinit {
        let driver = driver
        Task { @MainActor in driver.stop() }
    }
    private static func defaultDriver() -> any AnswerSpeechDriving {
        #if DEBUG && targetEnvironment(simulator)
        if ProcessInfo.processInfo.arguments.contains("--speech-test") { return TestAnswerSpeechDriver() }
        #endif
        return NativeAnswerSpeechDriver()
    }
    enum Result: Equatable { case spoken, interrupted, noVoice, busy, failed }
    /// Completion of the utterance in progress; always called exactly once (also when stopped or replaced).
    private var pending: (@MainActor (Result) -> Void)?
    /// Name and language of the voice used last (Diagnostics).
    private(set) var lastVoice: String?

    func speak(_ answer: String, language: AnswerLanguage) { say(answer, language: language) { _ in } }

    /// Speaks `text` and reports what really happened. A new utterance or `stop()` interrupts the current one.
    func say(_ text: String, language: AnswerLanguage, rateScale: Float = 1, done: @escaping @MainActor (Result) -> Void) {
        // Replace the current utterance without tearing the audio session down: the driver reuses a session that is
        // still active from the previous sentence (no gap between the sentences of one answer).
        generation += 1
        isSpeaking = false
        let replaced = pending; pending = nil
        replaced?(.interrupted)
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { done(.failed); return }
        let token = generation
        do {
            if let native = driver as? NativeAnswerSpeechDriver { native.rate = rate * rateScale; native.voiceIdentifier = voiceIdentifier }
            pending = done
            try driver.speak(text, language: language) { [weak self] event in
                guard let self, token == self.generation else { return }
                self.isSpeaking = false
                self.message = event == .finished ? "Finished speaking." : "Speech interrupted. Press Replay Answer to start again."
                let callback = self.pending; self.pending = nil
                callback?(event == .finished ? .spoken : .interrupted)
            }
            isSpeaking = true
            lastVoice = (driver as? NativeAnswerSpeechDriver)?.lastVoice
            message = "Speaking in \(language.title)."
        } catch {
            isSpeaking = false
            pending = nil
            switch error as? AnswerSpeechError {
            case .unavailable: message = "No available iOS voice for \(language.title). Choose another language or read the answer."; done(.noVoice)
            case .busy: message = "Audio is in use. Stop recording before speaking."; done(.busy)
            default: message = "Speech could not start. Try again after audio becomes available."; done(.failed)
            }
        }
    }
    func stop() {
        generation += 1
        driver.stop()
        isSpeaking = false
        message = "Ready to speak."
        let callback = pending; pending = nil
        callback?(.interrupted)
    }
    /// Test drivers always "have" a voice; the system driver checks the installed iOS voices.
    func hasVoice(_ language: AnswerLanguage) -> Bool { !(driver is NativeAnswerSpeechDriver) || Self.hasVoice(language) }
    /// An installed iOS voice exists for this language (otherwise the server's offline voice may be used).
    static func hasVoice(_ language: AnswerLanguage) -> Bool {
        AVSpeechSynthesisVoice.speechVoices().contains { $0.language.lowercased().hasPrefix(language.rawValue + "-") || $0.language == language.rawValue }
    }

    /// Ranking of an installed iOS voice for natural speech (higher is better; nil = never chosen automatically).
    /// Premium and Enhanced voices are Apple's on-device neural voices: free, offline once downloaded, no account and
    /// no network. Novelty voices (Bells, Zarvox…), the formant "Eloquence" voices (Eddy, Flo, Reed…) and Personal
    /// Voice are robotic or private, so only an explicit user choice uses them. Same quality: the user's own region
    /// for that language (e.g. en-GB), else a common default region.
    nonisolated static func rank(identifier: String, language voiceLanguage: String, quality: Int, novelty: Bool, personal: Bool,
                                 for language: AnswerLanguage, preferredRegions: [String]) -> Int? {
        let code = voiceLanguage.replacingOccurrences(of: "_", with: "-")
        guard code.lowercased().hasPrefix(language.rawValue + "-") || code.lowercased() == language.rawValue else { return nil }
        if novelty || personal || identifier.lowercased().contains("eloquence") { return nil }
        let defaults = ["en": ["en-US", "en-GB"], "fr": ["fr-FR"], "ar": ["ar-001", "ar-SA"]][language.rawValue] ?? []
        let regions = preferredRegions.filter { $0.lowercased().hasPrefix(language.rawValue + "-") } + defaults
        let region = regions.firstIndex { $0.caseInsensitiveCompare(code) == .orderedSame }.map { 10 - min($0, 9) } ?? 0
        return quality * 100 + region
    }
    /// The voice used for `language`: the user's choice when it speaks that language, else the best ranked one.
    static func bestVoice(for language: AnswerLanguage, preferred identifier: String = "",
                          voices: [AVSpeechSynthesisVoice] = AVSpeechSynthesisVoice.speechVoices()) -> AVSpeechSynthesisVoice? {
        if !identifier.isEmpty, let chosen = voices.first(where: { $0.identifier == identifier && $0.language.lowercased().hasPrefix(language.rawValue) }) {
            return chosen
        }
        let regions = Locale.preferredLanguages
        let ranked = voices.compactMap { voice -> (AVSpeechSynthesisVoice, Int)? in
            rank(identifier: voice.identifier, language: voice.language, quality: qualityRank(voice.quality),
                 novelty: voice.voiceTraits.contains(.isNoveltyVoice), personal: voice.voiceTraits.contains(.isPersonalVoice),
                 for: language, preferredRegions: regions).map { (voice, $0) }
        }
        // Only unusual voices installed: still speak (a robotic voice beats silence for a blind user).
        return ranked.max { $0.1 < $1.1 }?.0
            ?? voices.first { $0.language.lowercased().hasPrefix(language.rawValue + "-") || $0.language == language.rawValue }
    }
    nonisolated static func qualityRank(_ quality: AVSpeechSynthesisVoiceQuality) -> Int {
        switch quality { case .premium: 3; case .enhanced: 2; default: 1 }
    }
    nonisolated static func qualityName(_ quality: AVSpeechSynthesisVoiceQuality) -> String {
        switch quality { case .premium: "Premium"; case .enhanced: "Enhanced"; default: "Compact" }
    }
}

/// Shares the recorder's exclusive session lease; stale delegate callbacks cannot stop a replay.
@MainActor
final class NativeAnswerSpeechDriver: NSObject, AnswerSpeechDriving, AVSpeechSynthesizerDelegate {
    var rate: Float = 0.5
    private(set) var lastVoice: String?
    var voiceIdentifier = ""
    private let synthesizer = AVSpeechSynthesizer()
    private let id = UUID()
    private var utteranceID: ObjectIdentifier?
    private var completion: (@MainActor (SpeechEvent) -> Void)?
    private var original: (AVAudioSession.Category, AVAudioSession.Mode, AVAudioSession.CategoryOptions)?
    private var observers: [NSObjectProtocol] = []
    /// This driver configured the audio session and still holds it (also while lingering between sentences).
    private var sessionActive = false
    private var lingerTask: Task<Void, Never>?
    /// How long the session stays active after a sentence for the next one (below the 0.5 s microphone echo wait).
    static let linger: Duration = .milliseconds(400)

    override init() { super.init(); synthesizer.delegate = self }
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws {
        endUtterance()
        guard let voice = AnswerSpeechService.bestVoice(for: language, preferred: voiceIdentifier) else {
            endSession(); throw AnswerSpeechError.unavailable
        }
        lingerTask?.cancel(); lingerTask = nil
        if sessionActive && AudioSessionLease.shared.owns(id) {
            // The previous sentence's session is still active (lingering, or a replaced utterance): speak at once,
            // with no teardown and reconfiguration between the sentences of one answer.
            _ = AudioSessionLease.shared.acquire(id)   // ends the linger: no longer yieldable while speaking
        } else {
            sessionActive = false; original = nil   // taken over meanwhile (recorder/player): it was reconfigured
            guard AudioSessionLease.shared.acquire(id) else { throw AnswerSpeechError.busy }
            let session = AVAudioSession.sharedInstance()
            original = (session.category, session.mode, session.categoryOptions)
            sessionActive = true
            do {
                // Mix with VoiceOver instead of cutting off assistive navigation speech.
                try session.setCategory(.playback, mode: .spokenAudio, options: [.mixWithOthers])
                try session.setActive(true)
            } catch { stop(); throw AnswerSpeechError.session }
        }
        let session = AVAudioSession.sharedInstance()
        self.completion = completion
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = voice
        utterance.rate = min(0.7, max(0.3, rate))
        lastVoice = "\(voice.name) (\(voice.language), \(AnswerSpeechService.qualityName(voice.quality)))"
        let identifier = ObjectIdentifier(utterance)
        utteranceID = identifier
        for name in [AVAudioSession.interruptionNotification, AVAudioSession.routeChangeNotification,
                     AVAudioSession.mediaServicesWereResetNotification, AVAudioSession.mediaServicesWereLostNotification] {
            observers.append(NotificationCenter.default.addObserver(forName: name, object: session, queue: .main) { [weak self] note in
                if name == AVAudioSession.interruptionNotification,
                   note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt != AVAudioSession.InterruptionType.began.rawValue { return }
                if name == AVAudioSession.routeChangeNotification,
                   note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt == AVAudioSession.RouteChangeReason.categoryChange.rawValue { return }
                Task { @MainActor [weak self] in
                    guard let self, self.utteranceID == identifier else { return }
                    self.finish(.interrupted)
                }
            })
        }
        synthesizer.speak(utterance)
    }
    /// Stops speaking and releases the audio session at once (Stop, interruptions, urgent warnings).
    func stop() {
        endUtterance()
        endSession()
    }
    private func endUtterance() {
        utteranceID = nil
        completion = nil
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers.removeAll()
        synthesizer.stopSpeaking(at: .immediate)
    }
    private func endSession() {
        lingerTask?.cancel(); lingerTask = nil
        guard sessionActive else { return }
        sessionActive = false
        let saved = original; original = nil
        // Taken over by the recorder or the cue player while lingering: they configured the session; leave it.
        guard AudioSessionLease.shared.owns(id) else { return }
        let session = AVAudioSession.sharedInstance()
        try? session.setActive(false, options: .notifyOthersOnDeactivation)
        if let (category, mode, options) = saved { try? session.setCategory(category, mode: mode, options: options) }
        AudioSessionLease.shared.release(id)
    }
    private func finish(_ event: SpeechEvent) {
        guard utteranceID != nil else { return }
        let callback = completion
        endUtterance()
        if event == .finished {
            // Keep the session for the next sentence, but let the microphone or a warning tone take it at once.
            AudioSessionLease.shared.linger(id)
            lingerTask = Task { @MainActor [weak self] in
                try? await Task.sleep(for: Self.linger)
                guard !Task.isCancelled else { return }
                self?.endSession()
            }
        } else {
            endSession()
        }
        callback?(event)
    }
    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        completed(ObjectIdentifier(utterance), event: .finished)
    }
    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        completed(ObjectIdentifier(utterance), event: .interrupted)
    }
    nonisolated private func completed(_ id: ObjectIdentifier, event: SpeechEvent) {
        Task { @MainActor [weak self] in
            guard let self, self.utteranceID == id else { return }
            self.finish(event)
        }
    }
}

#if DEBUG && targetEnvironment(simulator)
/// Deterministic silent UI fixture. Production always uses AVSpeechSynthesizer.
@MainActor
private final class TestAnswerSpeechDriver: AnswerSpeechDriving {
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws {}
    func stop() {}
}
#endif
