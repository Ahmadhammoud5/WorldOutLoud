import Foundation
import SwiftUI

/// Settings that change how the Live assistant behaves (web services/preferences.ts). Every field is wired to real
/// behaviour in NativeLiveModel or the views. Stored on this iPhone only: never media, transcripts or credentials.
struct LivePreferences: Codable, Equatable, Sendable {
    enum Theme: String, Codable, CaseIterable, Sendable { case system, light, dark }
    enum TextSize: String, Codable, CaseIterable, Sendable { case standard, large, xlarge }
    enum CameraPosition: String, Codable, CaseIterable, Sendable { case back, front }

    /// Interface, session/OCR, warning and notice language.
    var language: UILanguage = .en
    /// Let Whisper detect the spoken language instead of sending the chosen one as a hint.
    var autoDetect = false
    /// Obstacle warnings from the backend risk layer (off: none are shown or spoken).
    var alertsOn = true
    /// Speak warnings with the app voice (off: warning tone only).
    var speakAlerts = true
    /// Decide the camera direction automatically: the back camera points where the user walks.
    var facingAuto = true
    /// Explicit direction when `facingAuto` is off.
    var facingForward = false
    /// Voice-activity listening: just talk, no button.
    var handsFree = true
    /// Speak answers and status with the app voice.
    var speakAnswers = true
    /// Short tones when listening starts again and when a question was heard.
    var cues = true
    /// Screen-reader mode: the app voice is silent; answers, warnings and status go to VoiceOver.
    var screenReader = false
    /// No on-device smooth preview; 960×540 capture at 24 frames/s. Sampling, warnings, voice, memory unchanged.
    var lowPower = false
    var theme: Theme = .system
    var textSize: TextSize = .standard
    var reduceMotion = false
    /// Supervisor camera card shown (hidden: no preview drawing or on-device masking work).
    var showCamera = true
    var camera: CameraPosition = .back
    // Native speech extras (AVSpeechSynthesizer).
    var speechRate = 0.5
    var voiceIdentifier = ""

    init() {}
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = LivePreferences()
        func value<T: Decodable>(_ key: CodingKeys, _ fallback: T) -> T { (try? c.decodeIfPresent(T.self, forKey: key)) ?? fallback }
        language = value(.language, d.language); autoDetect = value(.autoDetect, d.autoDetect)
        alertsOn = value(.alertsOn, d.alertsOn); speakAlerts = value(.speakAlerts, d.speakAlerts)
        facingAuto = value(.facingAuto, d.facingAuto); facingForward = value(.facingForward, d.facingForward)
        handsFree = value(.handsFree, d.handsFree); speakAnswers = value(.speakAnswers, d.speakAnswers)
        cues = value(.cues, d.cues); screenReader = value(.screenReader, d.screenReader); lowPower = value(.lowPower, d.lowPower)
        theme = value(.theme, d.theme); textSize = value(.textSize, d.textSize); reduceMotion = value(.reduceMotion, d.reduceMotion)
        showCamera = value(.showCamera, d.showCamera); camera = value(.camera, d.camera)
        speechRate = min(0.65, max(0.3, value(.speechRate, d.speechRate))); voiceIdentifier = value(.voiceIdentifier, d.voiceIdentifier)
    }

    /// The app voice is used (web: speakAnswers && !screenReader).
    var voiceAnswers: Bool { speakAnswers && !screenReader }
    var voiceAlerts: Bool { speakAlerts && !screenReader }

    static let key = "nativeLivePreferences"
    static func load(_ defaults: UserDefaults = .standard) -> LivePreferences {
        guard let data = defaults.data(forKey: key), let value = try? JSONDecoder().decode(LivePreferences.self, from: data) else { return LivePreferences() }
        return value
    }
    func save(_ defaults: UserDefaults = .standard) {
        if let data = try? JSONEncoder().encode(self) { defaults.set(data, forKey: Self.key) }
    }

    var colorScheme: ColorScheme? { switch theme { case .system: nil; case .light: .light; case .dark: .dark } }
    /// Text size choice as a minimum Dynamic Type size (the device setting is respected when it is larger).
    var minimumTypeSize: DynamicTypeSize? { switch textSize { case .standard: nil; case .large: .xLarge; case .xlarge: .xxxLarge } }
}
