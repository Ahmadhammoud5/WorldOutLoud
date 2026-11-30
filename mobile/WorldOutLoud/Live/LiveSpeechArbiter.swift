import Foundation

/// One voice at a time, most important first (port of web services/speechArbiter.ts).
///
/// Kinds, highest first:
///  - urgent:  an obstacle that appears to be getting closer, or "something very close". Interrupts anything that is
///             not itself urgent; an interrupted answer sentence is spoken again afterwards.
///  - answer:  the reply the user is waiting for (one item per streamed sentence, in order).
///  - warning: a newly seen obstacle. Spoken whenever nothing more important is waiting; never cut off; never jumps
///             ahead of an answer. Dropped (obsolete) if it could not start within `warningMaxAge`.
///  - notice:  state messages ("I'm listening", "My view is blurry"). Lowest; dropped when stale.
/// The same warning or notice sentence is never repeated within `repeatInterval` unless it is `repeatable`.
enum SpeechKind: Int, Comparable, Sendable {
    case notice = 0, warning = 1, answer = 2, urgent = 3
    static func < (a: SpeechKind, b: SpeechKind) -> Bool { a.rawValue < b.rawValue }
}

enum SpeechOutcome: String, Sendable {
    case spoken, noVoice = "no-voice", failed, skipped, interrupted, dropped, `repeat`
}

struct SpeechItem {
    let kind: SpeechKind
    let text: String
    /// Plays the item and calls `done` exactly once when playback ends or cannot start.
    let play: @MainActor (_ done: @escaping @MainActor (SpeechOutcome) -> Void) -> Void
    var onDone: (@MainActor (SpeechOutcome) -> Void)? = nil
    /// Identifies one answer (its sentences are cancelled together).
    var group: String? = nil
    var at: Date? = nil
    var repeatable = false
}

@MainActor
final class SpeechArbiter {
    static let warningMaxAge: TimeInterval = 6
    static let repeatInterval: TimeInterval = 8
    private static let maxAge: [SpeechKind: TimeInterval] = [.urgent: 5, .warning: warningMaxAge, .answer: 120, .notice: 8]
    private static let cancelledGroup = "cancelled:answer"

    private final class Entry {
        var item: SpeechItem; let at: Date; var interrupted = false; var resumed = false
        init(_ item: SpeechItem, at: Date) { self.item = item; self.at = at }
    }
    private var queue: [Entry] = []
    private var current: Entry?
    private var recent: [String: Date] = [:]
    private var generation = 0
    private let interruptPlayback: @MainActor () -> Void
    private let now: () -> Date

    /// Something started playing (pause the microphone first).
    var onBusy: (@MainActor () -> Void)?
    /// Nothing is playing or queued any more (the microphone may resume).
    var onIdle: (@MainActor () -> Void)?

    init(interruptPlayback: @escaping @MainActor () -> Void, now: @escaping () -> Date = { Date() }) {
        self.interruptPlayback = interruptPlayback; self.now = now
    }

    var playing: SpeechKind? { current?.item.kind }
    var busy: Bool { current != nil || !queue.isEmpty }
    var warningPending: Bool { ([current].compactMap { $0 } + queue).contains { $0.item.kind == .urgent || $0.item.kind == .warning } }

    func say(_ item: SpeechItem) {
        let entry = Entry(item, at: item.at ?? now())
        if item.kind != .answer {
            let queued = ([current].compactMap { $0 } + queue).contains { $0.item.kind != .answer && $0.item.text == item.text }
            if queued || (!item.repeatable && recent[item.text].map { now().timeIntervalSince($0) < Self.repeatInterval } == true) {
                item.onDone?(.repeat); return
            }
        }
        queue.append(entry)
        guard let current else { next(); return }
        let interrupts = item.kind > current.item.kind && (item.kind == .urgent || current.item.kind == .notice)
        if interrupts && !current.interrupted { current.interrupted = true; interruptPlayback() }
    }

    /// Removes queued items (and stops the playing one) that match, e.g. a superseded answer.
    func cancel(where match: (SpeechItem) -> Bool) {
        queue = queue.filter { entry in
            if match(entry.item) { entry.item.onDone?(.dropped); return false }
            return true
        }
        if let current, match(current.item) {
            current.interrupted = true
            if current.item.kind == .answer { current.item.group = Self.cancelledGroup }
            interruptPlayback()
        }
    }

    /// Stop Live / leaving: silence everything at once.
    func clear() {
        generation += 1
        let dropped = queue; queue = []
        dropped.forEach { $0.item.onDone?(.dropped) }
        if current != nil { current = nil; interruptPlayback() }
    }

    private func next() {
        let time = now()
        queue = queue.filter { entry in
            if time.timeIntervalSince(entry.at) <= (Self.maxAge[entry.item.kind] ?? 8) || entry.resumed { return true }
            entry.item.onDone?(.dropped); return false
        }
        guard !queue.isEmpty else { onIdle?(); return }
        // Highest rank first; first come, first served within a rank (answer sentences keep their order).
        var best = 0
        for (index, entry) in queue.enumerated() where entry.item.kind > queue[best].item.kind { best = index }
        let entry = queue.remove(at: best)
        start(entry)
    }

    private func start(_ entry: Entry) {
        current = entry
        let generation = self.generation
        onBusy?()
        var settled = false
        entry.item.play { [weak self] outcome in
            guard let self, !settled else { return }
            settled = true
            guard generation == self.generation, self.current === entry else { return }
            self.current = nil
            if entry.interrupted && entry.item.kind == .answer && entry.item.group != Self.cancelledGroup {
                // Resume the interrupted sentence after the urgent warning (before later sentences).
                let again = Entry(entry.item, at: entry.at); again.resumed = true
                self.queue.insert(again, at: 0)
            } else {
                if entry.item.kind != .answer && outcome == .spoken { self.recent[entry.item.text] = self.now() }
                entry.item.onDone?(entry.interrupted && outcome != .spoken ? .interrupted : outcome)
            }
            let time = self.now()
            self.recent = self.recent.filter { time.timeIntervalSince($0.value) <= Self.repeatInterval }
            self.next()
        }
    }
}

/// When to say "My view is blurry / too dark", "I can see again" and "connection lost" (port of web limitedNotice.ts).
/// Only a reason that persists for `limitedAfter` is announced; the same notice is not repeated within
/// `limitedRepeat`; "I can see again" is said once, only after a spoken notice and `restoreAfter` of clear view.
struct LimitedRecord: Equatable {
    var reason: String?; var since: Date?; var spoken: String?; var spokenAt: Date = .distantPast
    var clearSince: Date?; var lastSaid: [String: Date] = [:]
}
enum LimitedAction: Equatable { case notice(String), restored, connectionLost, connectionRestored }
enum LimitedNotice {
    static let limitedAfter: TimeInterval = 3, limitedRepeat: TimeInterval = 60, restoreAfter: TimeInterval = 2.5, offlineAfter: TimeInterval = 1.5
    /// Mapping from a limited reason to its spoken notice (web NOTICE_FOR).
    static let noticeFor: [String: NoticeKey] = ["dark": .limited_dark, "blur": .limited_blur, "motion_blur": .limited_blur,
                                                 "plain": .limited_plain, "bright": .limited_bright, "stalled": .limited_stalled]

    /// `canSpeak`: nothing else is speaking and the user is not talking (a notice then waits for the next tick).
    static func step(_ record: inout LimitedRecord, reason: String?, now: Date, canSpeak: Bool) -> LimitedAction? {
        if reason == nil || (record.spoken == "offline" && reason != "offline") {
            if record.reason != nil { record.reason = nil; record.since = nil; record.clearSince = now }
            if record.spoken == "offline" { record.spoken = nil; return .connectionRestored }
            if record.spoken != nil, let clear = record.clearSince, now.timeIntervalSince(clear) >= restoreAfter {
                record.spoken = nil
                return canSpeak ? .restored : nil
            }
            if reason == nil { return nil }
        }
        guard let reason else { return nil }
        record.clearSince = nil
        if record.reason != reason { record.reason = reason; record.since = now }
        if reason == "offline" {
            if record.spoken != "offline", now.timeIntervalSince(record.since ?? now) >= offlineAfter {
                record.spoken = "offline"; record.spokenAt = now; return .connectionLost
            }
            return nil
        }
        let due = now.timeIntervalSince(record.since ?? now) >= limitedAfter && record.spoken != reason &&
            (record.lastSaid[reason].map { now.timeIntervalSince($0) > limitedRepeat } ?? true)
        guard due, canSpeak else { return nil }
        record.spoken = reason; record.spokenAt = now; record.lastSaid[reason] = now
        return .notice(reason)
    }
}

/// Outcome of one spoken question (web `AskOutcome`).
enum AskOutcome: String, Sendable { case answered, notReady = "not-ready", noSpeech = "no-speech", noEvidence = "no-evidence", busy, failed, cancelled, session }

enum LiveRules {
    /// Only high-priority hazards are spoken at all (backend risk layer), so every urgent one may interrupt.
    static func urgent(_ alert: NativeAlert) -> Bool {
        alert.closer == true || alert.kind == "near_field" || alert.kind == "looming" || alert.priority == "high"
    }
    /// Spoken explanation of a failed question (web `noticeFor`); the on-screen error gives the details.
    static func notice(for outcome: AskOutcome, detail: String) -> NoticeKey? {
        switch outcome {
        case .noSpeech: return .not_heard
        case .busy: return .busy
        case .failed: return .failed
        case .noEvidence, .notReady:
            let text = detail.lowercased()
            if text.contains("too dark") { return .view_dark }
            if text.contains("historical evidence") || text.contains("visual memory") || text.contains("no matching") { return .no_memory }
            if text.contains("blur") || text.contains("motion") || text.contains("steady") { return .view_unclear }
            return .view_none
        default: return nil
        }
    }
    /// Why the current view cannot answer questions (camera overlay chip).
    static let issue: [String: String] = ["blur": "Blurry · obstacles still checked", "motion_blur": "Moving · obstacles still checked",
                                          "dark": "Too dark — add light", "plain": "Plain surface fills the view", "bright": "Too bright"]
    static let urgentHold: TimeInterval = 1.0       // an urgent warning waits at most this long for the user to finish
    static let resumeAfterSpeech: TimeInterval = 0.5 // room echo of the last sentence dies away before the microphone reopens
    static let stall: TimeInterval = 3
    static let bannerLifetime: TimeInterval = 8
    static let currentMaxAge: TimeInterval = 3
}

/// Elevation of the BACK camera's viewing direction above the horizon, in degrees (+90 up, -90 down), from the
/// gravity vector in device coordinates (CoreMotion, units of g). The back camera looks along the device's -z axis
/// and "up" is -gravity, so the elevation is asin(gravity.z): upright portrait → 0, flat screen up → -90.
/// Matches web deviceMotion.ts cameraElevation(beta, gamma).
enum DeviceTilt {
    static func cameraElevation(gravityZ: Double) -> Double { asin(max(-1, min(1, gravityZ))) * 180 / .pi }
    /// Spread (m/s²) of the acceleration magnitude above which the phone counts as moving: walking ~1-3, held still ~0.1-0.3.
    static let movingSpread = 0.6
    /// nil with fewer than 10 samples (too little evidence); otherwise whether the magnitude spread exceeds the threshold.
    static func moving(magnitudes: [Double]) -> Bool? {
        guard magnitudes.count >= 10 else { return nil }
        let mean = magnitudes.reduce(0, +) / Double(magnitudes.count)
        let variance = magnitudes.reduce(0) { $0 + ($1 - mean) * ($1 - mean) } / Double(magnitudes.count)
        return variance.squareRoot() > movingSpread
    }
}
