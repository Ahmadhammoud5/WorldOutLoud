@preconcurrency import AVFoundation
import Foundation

/// Short audio cues (web LiveAssistant earcon/cue/stopCue): synthesized in memory, never recorded or stored.
///  - warning: two quiet tones 880 → 660 Hz (~0.26 s) before an obstacle warning or a limited-view notice;
///  - ready:   one 1046 Hz tone, the microphone is open again;
///  - sent:    one 523 Hz tone, your question was heard and is being answered;
///  - stop:    660 → 440 Hz, Live has stopped.
enum LiveCue: String, CaseIterable, Sendable {
    case warning, ready, sent, stop
    struct Tone { let frequency: Double; let start: Double; let length: Double }
    var tones: [Tone] {
        switch self {
        case .warning: [Tone(frequency: 880, start: 0, length: 0.11), Tone(frequency: 660, start: 0.12, length: 0.11)]
        case .ready: [Tone(frequency: 1046, start: 0, length: 0.08)]
        case .sent: [Tone(frequency: 523, start: 0, length: 0.08)]
        case .stop: [Tone(frequency: 660, start: 0, length: 0.12), Tone(frequency: 440, start: 0.13, length: 0.12)]
        }
    }
    /// Starting gain and exponential decay time (web values; a phone speaker needs about twice the level).
    var envelope: (gain: Double, decay: Double) {
        switch self { case .warning: (0.28, 0.26); case .ready, .sent: (0.10, 0.09); case .stop: (0.16, 0.30) }
    }
    var duration: Double { (tones.map { $0.start + $0.length }.max() ?? 0) + 0.02 }

    /// 16-bit mono PCM WAV of this cue.
    func wav(sampleRate: Double = 44_100) -> Data {
        let count = Int(duration * sampleRate)
        var samples = [Int16](repeating: 0, count: count)
        let (gain, decay) = envelope
        for i in 0..<count {
            let t = Double(i) / sampleRate
            var value = 0.0
            for tone in tones where t >= tone.start && t < tone.start + tone.length {
                value += sin(2 * .pi * tone.frequency * (t - tone.start))
            }
            // Exponential ramp from `gain` to 0.001 over `decay` seconds, as in the Web Audio cue.
            let level = gain * pow(0.001 / gain, min(1, t / decay))
            samples[i] = Int16(max(-1, min(1, value * level)) * Double(Int16.max))
        }
        return LiveCue.wavFile(samples, sampleRate: Int(sampleRate))
    }
    static func wavFile(_ samples: [Int16], sampleRate: Int) -> Data {
        var data = Data()
        func append<T: FixedWidthInteger>(_ value: T) { withUnsafeBytes(of: value.littleEndian) { data.append(contentsOf: $0) } }
        let bytes = samples.count * 2
        data.append(contentsOf: Array("RIFF".utf8)); append(UInt32(36 + bytes)); data.append(contentsOf: Array("WAVE".utf8))
        data.append(contentsOf: Array("fmt ".utf8)); append(UInt32(16)); append(UInt16(1)); append(UInt16(1))
        append(UInt32(sampleRate)); append(UInt32(sampleRate * 2)); append(UInt16(2)); append(UInt16(16))
        data.append(contentsOf: Array("data".utf8)); append(UInt32(bytes))
        for sample in samples { append(sample) }
        return data
    }
}

/// Plays a cue or server-made speech (Piper WAV) under the app's exclusive audio-session lease, so it never overlaps
/// the recorder or AVSpeechSynthesizer. Mixes with VoiceOver instead of interrupting it. `done(true)` = played.
@MainActor
final class LiveAudioPlayer: NSObject, AVAudioPlayerDelegate {
    private(set) var isPlaying = false
    private(set) var lastState = "not used yet"
    private let id = UUID()
    private var player: AVAudioPlayer?
    private var completion: (@MainActor (Bool) -> Void)?
    private var guardTask: Task<Void, Never>?
    private var original: (AVAudioSession.Category, AVAudioSession.Mode, AVAudioSession.CategoryOptions)?
    /// Playing inside the recorder's active play-and-record session (a cue while the user is speaking).
    private var borrowed = false
    /// Playback that owns the audio session (the microphone must stay closed). A cue borrowed from the
    /// recorder's session does not: the question being recorded continues.
    var blocksMicrophone: Bool { isPlaying && !borrowed }
    private var cache: [LiveCue: Data] = [:]
    /// Unit tests and simulator UI fixtures play nothing (no audio hardware is assumed).
    var silent = false

    func play(_ cue: LiveCue, done: (@MainActor (Bool) -> Void)? = nil) {
        let data = cache[cue] ?? cue.wav()
        cache[cue] = data
        play(data: data, spoken: false, limit: cue.duration + 0.4, done: done)
    }
    /// A cue while the recorder holds the audio session: played through that play-and-record session without
    /// changing it (the recording keeps running). Returns false when the session cannot output audio.
    @discardableResult
    func playDuringRecording(_ cue: LiveCue) -> Bool {
        if silent { lastState = "silent (test)";return false }
        let session = AVAudioSession.sharedInstance()
        guard player == nil, session.category == .playAndRecord else { return false }
        let data = cache[cue] ?? cue.wav(); cache[cue] = data
        guard let player = try? AVAudioPlayer(data: data) else { return false }
        player.delegate = self; self.player = player; borrowed = true; isPlaying = true
        guard player.play() else { finish(played: false); return false }
        lastState = "playing during recording"
        guardTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(cue.duration + 0.3))
            guard !Task.isCancelled else { return }
            self?.finish(played: true)
        }
        return true
    }
    func play(wav data: Data, done: (@MainActor (Bool) -> Void)? = nil) {
        play(data: data, spoken: true, limit: 60, done: done)
    }
    private func play(data: Data, spoken: Bool, limit: Double, done: (@MainActor (Bool) -> Void)?) {
        stop()
        if silent { lastState = "silent (test)"; done?(false); return }
        guard AudioSessionLease.shared.acquire(id) else { lastState = "skipped: audio busy"; done?(false); return }
        let session = AVAudioSession.sharedInstance()
        original = (session.category, session.mode, session.categoryOptions)
        do {
            try session.setCategory(.playback, mode: spoken ? .spokenAudio : .default, options: [.mixWithOthers])
            try session.setActive(true)
            let player = try AVAudioPlayer(data: data)
            player.delegate = self
            self.player = player
            completion = done
            isPlaying = true
            guard player.play() else { throw AnswerSpeechError.session }
            lastState = "playing"
            guardTask = Task { [weak self] in
                try? await Task.sleep(for: .seconds(limit))
                guard !Task.isCancelled else { return }
                self?.finish(played: true)
            }
        } catch {
            lastState = "unavailable"
            completion = nil
            finish(played: false)
            done?(false)
        }
    }
    func stop() {
        guard player != nil || original != nil else { return }
        let callback = completion
        completion = nil
        finish(played: false)
        callback?(false)
    }
    private func finish(played: Bool) {
        guardTask?.cancel(); guardTask = nil
        player?.stop(); player?.delegate = nil; player = nil
        isPlaying = false; borrowed = false
        if let (category, mode, options) = original {
            original = nil
            let session = AVAudioSession.sharedInstance()
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            try? session.setCategory(category, mode: mode, options: options)
            AudioSessionLease.shared.release(id)
        }
        if played { lastState = "played" }
        let callback = completion
        completion = nil
        callback?(played)
    }
    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        let id = ObjectIdentifier(player)
        Task { @MainActor [weak self] in
            guard let self, let current = self.player, ObjectIdentifier(current) == id else { return }
            self.finish(played: flag)
        }
    }
    nonisolated func audioPlayerDecodeErrorDidOccur(_ player: AVAudioPlayer, error: (any Error)?) {
        let id = ObjectIdentifier(player)
        Task { @MainActor [weak self] in
            guard let self, let current = self.player, ObjectIdentifier(current) == id else { return }
            self.finish(played: false)
        }
    }
}
