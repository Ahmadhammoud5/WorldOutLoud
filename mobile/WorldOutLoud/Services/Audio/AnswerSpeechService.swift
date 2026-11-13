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
    func speak(_ answer: String, language: AnswerLanguage) {
        stop()
        guard !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let token = generation
        do {
            try driver.speak(answer, language: language) { [weak self] event in
                guard let self, token == self.generation else { return }
                self.isSpeaking = false
                self.message = event == .finished ? "Finished speaking." : "Speech interrupted. Press Replay Answer to start again."
            }
            isSpeaking = true
            message = "Speaking answer in \(language.title)."
        } catch {
            isSpeaking = false
            switch error as? AnswerSpeechError {
            case .unavailable: message = "No available iOS voice for \(language.title). Choose another language or read the answer."
            case .busy: message = "Audio is in use. Stop recording before speaking."
            default: message = "Speech could not start. Try again after audio becomes available."
            }
        }
    }
    func stop() {
        generation += 1
        driver.stop()
        isSpeaking = false
        message = "Ready to speak."
    }
}

/// Shares the recorder's exclusive session lease; stale delegate callbacks cannot stop a replay.
@MainActor
final class NativeAnswerSpeechDriver: NSObject, AnswerSpeechDriving, AVSpeechSynthesizerDelegate {
    private let synthesizer = AVSpeechSynthesizer()
    private let id = UUID()
    private var utteranceID: ObjectIdentifier?
    private var completion: (@MainActor (SpeechEvent) -> Void)?
    private var original: (AVAudioSession.Category, AVAudioSession.Mode, AVAudioSession.CategoryOptions)?
    private var observers: [NSObjectProtocol] = []

    override init() { super.init(); synthesizer.delegate = self }
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws {
        stop()
        let voices = AVSpeechSynthesisVoice.speechVoices()
        guard let voice = voices.first(where: { $0.language.lowercased().hasPrefix(language.rawValue + "-") || $0.language == language.rawValue }) else {
            throw AnswerSpeechError.unavailable
        }
        guard AudioSessionLease.shared.acquire(id) else { throw AnswerSpeechError.busy }
        let session = AVAudioSession.sharedInstance()
        original = (session.category, session.mode, session.categoryOptions)
        do {
            // Mix with VoiceOver instead of cutting off assistive navigation speech.
            try session.setCategory(.playback, mode: .spokenAudio, options: [.mixWithOthers])
            try session.setActive(true)
        } catch { stop(); throw AnswerSpeechError.session }
        self.completion = completion
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = voice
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
    func stop() {
        utteranceID = nil
        completion = nil
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers.removeAll()
        synthesizer.stopSpeaking(at: .immediate)
        if let (category, mode, options) = original {
            original = nil
            let session = AVAudioSession.sharedInstance()
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            try? session.setCategory(category, mode: mode, options: options)
            AudioSessionLease.shared.release(id)
        }
    }
    private func finish(_ event: SpeechEvent) {
        guard utteranceID != nil else { return }
        let callback = completion
        stop()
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
