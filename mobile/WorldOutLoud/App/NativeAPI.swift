import Foundation
import UIKit

struct NativeGrant: Codable, Sendable { let token: String; let expires_in: Int; let `protocol`: String }
struct NativeSession: Codable, Sendable { let id: String; let token: String; let expires_at: String; let `protocol`: String }

/// Optional parts of a response are decoded leniently: an unexpected shape in a diagnostic field must never make a
/// processed frame or an answer look failed.
private extension KeyedDecodingContainer {
    func lenient<T: Decodable>(_ type: T.Type, _ key: Key) -> T? { (try? decodeIfPresent(type, forKey: key)) ?? nil }
}

/// Face-privacy report for one frame (backend privacy.py): positions and counts only, never pixels.
struct NativePrivacy: Codable, Sendable, Equatable {
    struct Candidate: Codable, Sendable, Equatable { let source: String?; let score: Double?; let kept: Bool?; let box: [Double]? }
    struct Mask: Codable, Sendable, Equatable { let source: String?; let score: Double?; let reason: String? }
    let status: String
    let regions: Int?
    var faces: Int? = nil
    var pose_heads: Int? = nil
    var small_person_bands: Int? = nil
    /// Normalized xyxy boxes masked on the server for this frame (they feed the smooth on-device preview).
    var boxes: [[Double]]? = nil
    var candidates: [Candidate]? = nil
    var masks: [Mask]? = nil
    var milliseconds: Double? = nil
    var redacted_frames: Int? = nil
    var refused_frames: Int? = nil
    init(status: String, regions: Int?) { self.status = status; self.regions = regions }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        status = try c.decode(String.self, forKey: .status)
        regions = c.lenient(Int.self, .regions); faces = c.lenient(Int.self, .faces); pose_heads = c.lenient(Int.self, .pose_heads)
        small_person_bands = c.lenient(Int.self, .small_person_bands); boxes = c.lenient([[Double]].self, .boxes)
        candidates = c.lenient([Candidate].self, .candidates); masks = c.lenient([Mask].self, .masks)
        milliseconds = c.lenient(Double.self, .milliseconds); redacted_frames = c.lenient(Int.self, .redacted_frames)
        refused_frames = c.lenient(Int.self, .refused_frames)
    }
}

/// Backend frame-quality report (selection.py): usability and why a view cannot answer questions.
struct NativeQuality: Codable, Sendable, Equatable {
    let usable: Bool
    let issue: String?
    let sharpness: Double?
    let baseline: Double?
    let brightness: Double?
    let sharpness_floor: Double?
}

/// Server-generated obstacle alert for exactly one live frame (awareness.py).
struct NativeAlert: Codable, Sendable, Equatable, Identifiable {
    let id: Int
    let label: String?
    let direction: String?
    let facing: String?
    let closer: Bool?
    let text: String
    let language: String?
    let kind: String?
    let priority: String?
    let reason: String?
}
struct NativeCandidate: Codable, Sendable, Equatable {
    let label: String
    let confidence: Double?
    let position: String?
    let decision: String?
    let verification: String?
    let growth: String?
    let kind: String?
    let risk: String?
    let risk_reason: String?
    let on_surface: Bool?
}
struct NativeAwareness: Codable, Sendable, Equatable {
    struct Obstacle: Codable, Sendable, Equatable { let label: String; let direction: String? }
    struct CameraMotion: Codable, Sendable, Equatable { let steady: Bool?; let reliable: Bool?; let reason: String?; let shift: Double?; let scale: Double?; let rotation_deg: Double? }
    struct Expansion: Codable, Sendable, Equatable { let scale: Double?; let response: Double?; let std: Double?; let flat: Bool?; let reliable: Bool? }
    struct Hazard: Codable, Sendable, Equatable {
        let detected: Int?; let with_proximity_evidence: [String]?; let confirmed_hazards: [String]?; let alerts: [Int]?
        let why_silent: String?; let expansion: Expansion?
    }
    struct Looming: Codable, Sendable, Equatable { let ttc: Double?; let frames: Int? }
    let status: String
    let reason: String?
    var facing: String? = nil
    var obstacles: [Obstacle] = []
    var alerts: [NativeAlert] = []
    var detector_ms: Double? = nil
    var candidates: [NativeCandidate] = []
    var stats: [String: Int]? = nil
    var degraded: String? = nil
    /// The view has STAYED poor (sustained darkness or severe blur): the only case announced.
    var limited: String? = nil
    var camera: CameraMotion? = nil
    var person_check: String? = nil
    var hazard: Hazard? = nil
    var looming: Looming? = nil
    init(status: String, reason: String?, alerts: [NativeAlert] = [], limited: String? = nil) {
        self.status = status; self.reason = reason; self.alerts = alerts; self.limited = limited
    }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        status = try c.decode(String.self, forKey: .status)
        reason = c.lenient(String.self, .reason); facing = c.lenient(String.self, .facing)
        obstacles = c.lenient([Obstacle].self, .obstacles) ?? []
        // Bounded, well-formed alerts only (web: integer id, text up to 200 characters).
        alerts = Array((c.lenient([NativeAlert].self, .alerts) ?? []).filter { $0.text.count <= 200 && !$0.text.isEmpty }.prefix(4))
        detector_ms = c.lenient(Double.self, .detector_ms)
        candidates = Array((c.lenient([NativeCandidate].self, .candidates) ?? []).prefix(8))
        stats = c.lenient([String: Int].self, .stats); degraded = c.lenient(String.self, .degraded)
        limited = c.lenient(String.self, .limited); camera = c.lenient(CameraMotion.self, .camera)
        person_check = c.lenient(String.self, .person_check); hazard = c.lenient(Hazard.self, .hazard)
        looming = c.lenient(Looming.self, .looming)
    }
}

struct NativeFrameAck: Codable, Sendable {
    let sequence: UInt64
    let acknowledgment: String
    let stored: Bool
    let reason: String?
    let current_ready: Bool?
    let privacy: NativePrivacy?
    let preview: String?
    let id: Int?
    var sampled_at: String? = nil
    var quality: NativeQuality? = nil
    var awareness: NativeAwareness? = nil
    var timings_ms: [String: Double]? = nil
    /// Text was seen but not read confidently: the next samples are sent at full detail.
    var detail_wanted: Bool? = nil
    init(sequence: UInt64, acknowledgment: String, stored: Bool, reason: String?, current_ready: Bool?, privacy: NativePrivacy?,
         preview: String?, id: Int?, sampled_at: String? = nil, quality: NativeQuality? = nil, awareness: NativeAwareness? = nil,
         timings_ms: [String: Double]? = nil, detail_wanted: Bool? = nil) {
        self.sequence = sequence; self.acknowledgment = acknowledgment; self.stored = stored; self.reason = reason
        self.current_ready = current_ready; self.privacy = privacy; self.preview = preview; self.id = id; self.sampled_at = sampled_at
        self.quality = quality; self.awareness = awareness; self.timings_ms = timings_ms; self.detail_wanted = detail_wanted
    }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sequence = try c.decode(UInt64.self, forKey: .sequence)
        acknowledgment = try c.decode(String.self, forKey: .acknowledgment)
        stored = try c.decode(Bool.self, forKey: .stored)
        reason = c.lenient(String.self, .reason); current_ready = c.lenient(Bool.self, .current_ready)
        privacy = c.lenient(NativePrivacy.self, .privacy); preview = c.lenient(String.self, .preview); id = c.lenient(Int.self, .id)
        sampled_at = c.lenient(String.self, .sampled_at); quality = c.lenient(NativeQuality.self, .quality)
        awareness = c.lenient(NativeAwareness.self, .awareness); timings_ms = c.lenient([String: Double].self, .timings_ms)
        detail_wanted = c.lenient(Bool.self, .detail_wanted)
    }
}

/// Sign event cited by a memory answer (events.py).
struct NativeMemoryCitation: Codable, Sendable, Equatable {
    struct Alternative: Codable, Sendable, Equatable { let event_id: Int?; let text: String; let seen_at: String? }
    let text: String
    let kind: String?
    let door: String?
    let confidence: Double?
    let seen_at: String?
    let alternatives: [Alternative]?
}
struct NativePerception: Codable, Sendable, Equatable {
    struct Object: Codable, Sendable, Equatable { let label: String; let confidence: Double? }
    let objects: [Object]?
    let ocr_text: String?
}

struct NativeAnswer: Codable, Sendable, Equatable {
    let question: String; let answer: String; let language: String?
    let evidence_mode: String; let evidence_source: String?
    let frame_id: Int?; let sampled_at: String?
    let total_seconds: Double; let transcription_seconds: Double
    let answering_seconds: Double?; let vision_model: String?; let speech_model: String?
    var question_id: Int? = nil
    var retrieval_seconds: Double? = nil
    var evidence_age_seconds: Double? = nil
    var frame_sequence: Int? = nil
    /// Thumbnail (base64 JPEG, server-redacted) of the exact frame the model was given.
    var evidence_preview: String? = nil
    var memory: NativeMemoryCitation? = nil
    var perception: NativePerception? = nil
    var speech_model_note: String? = nil
    var speech_device: String? = nil
    var answer_source: String? = nil
    var vision_gpu_fraction: Double? = nil
    var valid: Bool {
        !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
        ["current", "historical"].contains(evidence_mode) && total_seconds.isFinite && total_seconds >= 0 &&
        transcription_seconds.isFinite && transcription_seconds >= 0
    }
    init(question: String, answer: String, language: String?, evidence_mode: String, evidence_source: String?, frame_id: Int?,
         sampled_at: String?, total_seconds: Double, transcription_seconds: Double, answering_seconds: Double?,
         vision_model: String?, speech_model: String?) {
        self.question = question; self.answer = answer; self.language = language; self.evidence_mode = evidence_mode
        self.evidence_source = evidence_source; self.frame_id = frame_id; self.sampled_at = sampled_at; self.total_seconds = total_seconds
        self.transcription_seconds = transcription_seconds; self.answering_seconds = answering_seconds
        self.vision_model = vision_model; self.speech_model = speech_model
    }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        question = try c.decode(String.self, forKey: .question); answer = try c.decode(String.self, forKey: .answer)
        language = c.lenient(String.self, .language); evidence_mode = try c.decode(String.self, forKey: .evidence_mode)
        evidence_source = c.lenient(String.self, .evidence_source); frame_id = c.lenient(Int.self, .frame_id)
        sampled_at = c.lenient(String.self, .sampled_at)
        total_seconds = try c.decode(Double.self, forKey: .total_seconds)
        transcription_seconds = try c.decode(Double.self, forKey: .transcription_seconds)
        answering_seconds = c.lenient(Double.self, .answering_seconds); vision_model = c.lenient(String.self, .vision_model)
        speech_model = c.lenient(String.self, .speech_model); question_id = c.lenient(Int.self, .question_id)
        retrieval_seconds = c.lenient(Double.self, .retrieval_seconds); evidence_age_seconds = c.lenient(Double.self, .evidence_age_seconds)
        frame_sequence = c.lenient(Int.self, .frame_sequence)
        let preview = c.lenient(String.self, .evidence_preview)
        evidence_preview = preview.flatMap { $0.count <= 600_000 ? $0 : nil }
        memory = c.lenient(NativeMemoryCitation.self, .memory); perception = c.lenient(NativePerception.self, .perception)
        speech_model_note = c.lenient(String.self, .speech_model_note); speech_device = c.lenient(String.self, .speech_device)
        answer_source = c.lenient(String.self, .answer_source); vision_gpu_fraction = c.lenient(Double.self, .vision_gpu_fraction)
    }
}

/// A stored, server-redacted frame of this session (GET /sessions/{id}/frames).
struct NativeStoredFrame: Decodable, Identifiable, Sendable, Equatable {
    struct Object: Decodable, Sendable, Equatable { let label: String; let confidence: Double?; let x1: Double?; let y1: Double?; let x2: Double?; let y2: Double? }
    struct OCRLine: Decodable, Sendable, Equatable { let coordinates: [[Double]]? }
    struct OCREvidence: Decodable, Sendable, Equatable { let language: String?; let text: String?; let lines: [OCRLine]? }
    let id: Int; let sampled_at: String?
    var width: Double? = nil
    var height: Double? = nil
    var detector: String? = nil
    var ocr_text: String? = nil
    var objects: [Object] = []
    var ocr_evidence: OCREvidence? = nil
    init(id: Int, sampled_at: String?) { self.id = id; self.sampled_at = sampled_at }
    enum CodingKeys: String, CodingKey { case id, sampled_at, width, height, detector, ocr_text, objects, ocr_evidence }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id); sampled_at = c.lenient(String.self, .sampled_at)
        width = c.lenient(Double.self, .width); height = c.lenient(Double.self, .height); detector = c.lenient(String.self, .detector)
        ocr_text = c.lenient(String.self, .ocr_text); objects = c.lenient([Object].self, .objects) ?? []
        ocr_evidence = c.lenient(OCREvidence.self, .ocr_evidence)
    }
}
/// A remembered sign or text (GET /sessions/{id}/events): actual OCR memory of this session only.
struct NativeEvent: Decodable, Identifiable, Sendable, Equatable {
    let id: Int; let text: String; let kind: String
    var frame_id: Int? = nil
    var confidence: Double? = nil
    var language: String? = nil
    var door: String? = nil
    var last_seen: String? = nil
    init(id: Int, text: String, kind: String) { self.id = id; self.text = text; self.kind = kind }
    enum CodingKeys: String, CodingKey { case id, text, kind, frame_id, confidence, language, door, last_seen }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id); text = try c.decode(String.self, forKey: .text)
        kind = c.lenient(String.self, .kind) ?? "text"; frame_id = c.lenient(Int.self, .frame_id)
        confidence = c.lenient(Double.self, .confidence); language = c.lenient(String.self, .language)
        door = c.lenient(String.self, .door); last_seen = c.lenient(String.self, .last_seen)
    }
}
/// A stored question of this session (GET /sessions/{id}/questions).
struct NativeQuestionRecord: Decodable, Identifiable, Sendable, Equatable {
    struct Response: Decodable, Sendable, Equatable { let question: String?; let answer: String?; let language: String? }
    let id: Int; let received_at: String?; let frame_id: Int?; let evidence_mode: String?; let response: Response?
    enum CodingKeys: String, CodingKey { case id, received_at, frame_id, evidence_mode, response }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id); received_at = c.lenient(String.self, .received_at)
        frame_id = c.lenient(Int.self, .frame_id); evidence_mode = c.lenient(String.self, .evidence_mode)
        response = c.lenient(Response.self, .response)
    }
}
struct NativeRuntime: Decodable, Sendable, Equatable {
    struct Whisper: Decodable, Sendable, Equatable { let model: String?; let device: String?; var gpu_allowed: Bool? = nil }
    struct Note: Decodable, Sendable, Equatable { let text: String }
    struct Power: Decodable, Sendable, Equatable { let on_battery: Bool?; let battery_percent: Double? }
    let qwen_loaded: Bool?; let qwen_gpu_fraction: Double?; let whisper: Whisper?
    var notes: [Note]? = nil
    var power: Power? = nil
    enum CodingKeys: String, CodingKey { case qwen_loaded, qwen_gpu_fraction, whisper, notes, power }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        qwen_loaded = c.lenient(Bool.self, .qwen_loaded); qwen_gpu_fraction = c.lenient(Double.self, .qwen_gpu_fraction)
        whisper = c.lenient(Whisper.self, .whisper); notes = c.lenient([Note].self, .notes); power = c.lenient(Power.self, .power)
    }
}
struct NativeSessionStatus: Decodable, Sendable, Equatable {
    let expires_at: String; let detector: String; let ocr_enabled: Bool; let model_readiness: String
    var last_sequence: UInt64? = nil
    var language: String? = nil
    /// Offline (Piper) server voices by language; used only when no iOS voice is installed.
    var speech_voices: [String: String]? = nil
    /// The laptop's natural voice by language (Kokoro: English, French); used for answers when chosen in Settings.
    var speech_natural_voices: [String: String]? = nil
    enum CodingKeys: String, CodingKey { case expires_at, detector, ocr_enabled, model_readiness, last_sequence, language, speech_voices, speech_natural_voices }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        expires_at = try c.decode(String.self, forKey: .expires_at); detector = c.lenient(String.self, .detector) ?? "unknown"
        ocr_enabled = c.lenient(Bool.self, .ocr_enabled) ?? false; model_readiness = c.lenient(String.self, .model_readiness) ?? "unknown"
        last_sequence = c.lenient(UInt64.self, .last_sequence); language = c.lenient(String.self, .language)
        speech_voices = c.lenient([String: String].self, .speech_voices)
        speech_natural_voices = c.lenient([String: String].self, .speech_natural_voices)
    }
}

/// One sentence of a streamed answer, released by the server after its safety guard (routes.PhraseStream).
struct NativePhrase: Sendable, Equatable { let index: Int; let text: String; let language: String?; let audio: Data? }
/// Whether the streamed sentences already delivered the whole final answer.
struct NativeStreamInfo: Sendable, Equatable { let complete: Bool; let phrases: Int; let audio: Data?; let firstPhraseSeconds: Double? }

/// HTTP failure with the backend's `detail` (string form), used where the message decides the spoken notice.
struct NativeHTTPFailure: Error, Equatable { let status: Int; let detail: String }

enum NativeAPIError: Error, LocalizedError, Equatable {
    case invalidCode, invalidResponse, http(Int), connection, tls
    var errorDescription: String? {
        switch self {
        case .invalidCode: "Enter exactly six digits from the computer."
        case .invalidResponse: "The server returned an invalid response. Check the backend version."
        case .connection: "Connection lost. Check Wi-Fi and the server address. No question was retried."
        case .tls: "Certificate not trusted or does not match this address. Check the computer certificate and iPhone CA trust."
        case .http(let status):
            switch status {
            case 401: "Pairing code is wrong, used or expired, or authorization expired. Obtain a fresh code on the computer."
            case 403: "Access refused. Use the exact LAN HTTPS address enabled by the launcher."
            case 404: "No suitable fresh or historical evidence, or this backend does not support native pairing."
            case 409: "Sequence conflict. Use this session with one sender only."
            case 422: "No usable speech or invalid request. Record again and check the selected language."
            case 429: "Server busy, pairing locked for 30 seconds, or four device grants exist. Wait and check the computer before trying again."
            case 503: "A backend model or service is unavailable. Check the computer's diagnostics."
            case 504: "AI processing timed out. Check the backend before explicitly retrying."
            default: "Backend request failed (HTTP \(status))."
            }
        }
    }
}

/// Transports able to deliver a response line by line as it arrives (NDJSON answer streaming).
protocol HTTPLineTransport: Sendable {
    func lines(for request: URLRequest) async throws -> (URLResponse, AsyncThrowingStream<String, Error>)
}
extension URLSessionTransport: HTTPLineTransport {
    func lines(for request: URLRequest) async throws -> (URLResponse, AsyncThrowingStream<String, Error>) {
        let (bytes, response) = try await session.bytes(for: request)
        let stream = AsyncThrowingStream<String, Error> { continuation in
            let task = Task {
                do { for try await line in bytes.lines { continuation.yield(line) }; continuation.finish() }
                catch { continuation.finish(throwing: error) }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
        return (response, stream)
    }
}

/// Ephemeral URLSession transport rejects redirects and uses system certificate validation.
/// All capabilities remain in memory; no cookies, logging, media files or URL credentials.
struct NativeAPI: Sendable {
    let origin: URL
    let transport: any HTTPTransport
    init(origin: URL, transport: any HTTPTransport = URLSessionTransport()) { self.origin = origin; self.transport = transport }
    func request(_ path: String, method: String = "GET", token: String? = nil,
                 body: Data? = nil, contentType: String? = nil, timeout: Double = 20) -> URLRequest {
        var r = URLRequest(url: origin.appendingPathComponent(path))
        r.httpMethod = method; r.timeoutInterval = timeout; r.httpBody = body
        r.setValue("1", forHTTPHeaderField: "X-WOL-Native")
        if let token { r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let contentType { r.setValue(contentType, forHTTPHeaderField: "Content-Type") }
        return r
    }
    private static func mapped(_ error: Error) -> Error {
        if error is CancellationError { return CancellationError() }
        if let e = error as? NativeAPIError { return e }
        if let e = error as? NativeHTTPFailure { return e }
        if let e = error as? URLError {
            if e.code == .cancelled { return CancellationError() }
            if [.serverCertificateUntrusted, .serverCertificateHasBadDate, .serverCertificateHasUnknownRoot,
                .serverCertificateNotYetValid, .secureConnectionFailed].contains(e.code) { return NativeAPIError.tls }
            if e.code == .timedOut { return NativeAPIError.connection }
        }
        return NativeAPIError.connection
    }
    /// Response data and headers; non-2xx statuses throw `.http(status)`.
    func exchange(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        do {
            try Task.checkCancellation()
            let (data, response) = try await transport.send(request)
            try Task.checkCancellation()
            guard let response = response as? HTTPURLResponse else { throw NativeAPIError.invalidResponse }
            guard (200...299).contains(response.statusCode) else { throw NativeAPIError.http(response.statusCode) }
            guard data.count <= 16 * 1024 * 1024 else { throw NativeAPIError.invalidResponse }
            return (data, response)
        } catch { throw Self.mapped(error) }
    }
    func send(_ request: URLRequest) async throws -> Data { try await exchange(request).0 }
    func decode<T: Decodable>(_ type: T.Type, request: URLRequest) async throws -> T {
        let data = try await send(request)
        guard let result = try? JSONDecoder().decode(type, from: data) else { throw NativeAPIError.invalidResponse }
        return result
    }
    func health() async throws {
        struct Health: Decodable { let status: String }
        let h = try await decode(Health.self, request: request("health"))
        guard h.status == "ok" else { throw NativeAPIError.invalidResponse }
    }
    func pair(_ code: String) async throws -> NativeGrant {
        guard Self.validCode(code) else { throw NativeAPIError.invalidCode }
        let body = try JSONEncoder().encode(["code":code])
        let result = try await decode(NativeGrant.self, request: request("native/pair", method: "POST", body: body, contentType: "application/json"))
        guard result.protocol == "1.0", Self.validCapability(result.token), result.expires_in > 0 else { throw NativeAPIError.invalidResponse }
        return result
    }
    nonisolated static func validCapability(_ token: String) -> Bool { (32...128).contains(token.count) && token.utf8.allSatisfy { (48...57).contains($0) || (65...90).contains($0) || (97...122).contains($0) || $0 == 45 || $0 == 95 } }
    nonisolated static func validCode(_ code: String) -> Bool { code.count == 6 && code.utf8.allSatisfy { (48...57).contains($0) } }
    func start(grant: String, language: String) async throws -> NativeSession {
        struct Consent: Encodable { let consent = true; let language: String }
        let body = try JSONEncoder().encode(Consent(language: language))
        let result = try await decode(NativeSession.self, request: request("native/session", method: "POST", token: grant, body: body, contentType: "application/json", timeout: 130))
        guard result.protocol == "1.0", UUID(uuidString: result.id) != nil, Self.validCapability(result.token),
              Self.date(result.expires_at).map({ $0 > Date() }) == true else { throw NativeAPIError.invalidResponse }
        return result
    }
    func end(grant: String, disconnect: Bool = false) async throws {
        _ = try await send(request(disconnect ? "native/grant" : "native/session", method: "DELETE", token: grant))
    }
    func sessionRequest(_ path: String, session: NativeSession, method: String = "GET", body: Data? = nil,
                        contentType: String? = nil, timeout: Double = 20) -> URLRequest {
        request("sessions/\(session.id)/\(path)", method: method, token: session.token, body: body, contentType: contentType, timeout: timeout)
    }
    func status(session: NativeSession) async throws -> NativeSessionStatus {
        try await decode(NativeSessionStatus.self, request: request("sessions/\(session.id)", token: session.token))
    }
    func runtime(session: NativeSession) async throws -> NativeRuntime {
        try await decode(NativeRuntime.self, request: sessionRequest("runtime", session: session, timeout: 5))
    }

    /// Uploads one sampled JPEG. `sequence` is the session's wire sequence (it must increase across camera restarts);
    /// it defaults to the local frame sequence. Tilt and movement are sent only when the motion sensor has them.
    func upload(frame: StreamingFrame, session: NativeSession, sequence: UInt64? = nil, facing: String = "unknown",
                pitch: Double? = nil, moving: Bool? = nil, timeout: Double = 25) async throws -> NativeFrameAck {
        let wire = sequence ?? frame.sequence
        guard wire <= 9_007_199_254_740_991, !frame.image.jpegData.isEmpty, frame.image.jpegData.count <= 10 * 1024 * 1024,
              ["forward", "unknown"].contains(facing) else { throw NativeAPIError.invalidResponse }
        var fields = [("sequence",String(wire)),("sampled_at",String(frame.image.receivedAt.timeIntervalSince1970)),("camera_facing",facing)]
        if let pitch, pitch.isFinite { fields.append(("camera_pitch", String(format: "%.1f", max(-90, min(90, pitch))))) }
        if let moving { fields.append(("device_moving", moving ? "1" : "0")) }
        let multipart = NativeMultipart(fields: fields, file: frame.image.jpegData, name: "image", filename: "frame.jpg", mime: "image/jpeg")
        let ack = try await decode(NativeFrameAck.self, request: request("sessions/\(session.id)/frames", method: "POST", token: session.token,
                       body: multipart.data, contentType: multipart.contentType, timeout: timeout))
        guard ack.sequence == wire, ack.acknowledgment == "processed" else { throw NativeAPIError.invalidResponse }
        return ack
    }
    func ask(audio: Data, session: NativeSession, language: String?, mode: String, frameID: Int?) async throws -> NativeAnswer {
        guard !audio.isEmpty, audio.count <= AudioRecordingLimits.maxBytes,
              ["current","auto","historical"].contains(mode), mode != "historical" || frameID != nil else { throw NativeAPIError.invalidResponse }
        var fields = [("mode",mode),("speech","local")]
        if let language { fields.append(("language_hint",language)) }
        if let frameID { fields.append(("frame_id",String(frameID))) }
        let m = NativeMultipart(fields: fields, file: audio, name: "audio", filename: "question.m4a", mime: "audio/mp4")
        let result = try await decode(NativeAnswer.self, request: request("sessions/\(session.id)/assistant/ask", method: "POST", token: session.token,
                       body: m.data, contentType: m.contentType, timeout: 300))
        guard Self.provenanceValid(result, mode: mode, frameID: frameID) else { throw NativeAPIError.invalidResponse }
        return result
    }
    static func provenanceValid(_ answer: NativeAnswer, mode: String, frameID: Int?) -> Bool {
        answer.valid && (mode == "auto" || mode == answer.evidence_mode) && (frameID == nil || answer.frame_id == frameID)
    }

    /// Streamed question (POST stream=true, NDJSON): each released sentence is handed to `onPhrase` as soon as it
    /// arrives, so speech can start before a long answer is complete. Errors carry the backend detail.
    /// `speech` "piper" asks the server for offline WAV audio (only when no iOS voice exists for the language);
    /// "natural" for the laptop's natural voice (chosen in Settings).
    func askStreaming(audio: Data, session: NativeSession, language: String?, mode: String, frameID: Int?, speech: String = "local",
                      onPhrase: @escaping @MainActor @Sendable (NativePhrase) -> Void) async throws -> (NativeAnswer, NativeStreamInfo?) {
        guard !audio.isEmpty, audio.count <= AudioRecordingLimits.maxBytes, ["local", "piper", "natural"].contains(speech),
              ["current","auto","historical"].contains(mode), mode != "historical" || frameID != nil else { throw NativeAPIError.invalidResponse }
        var fields = [("mode",mode),("stream","true"),("speech",speech)]
        if let language { fields.append(("language_hint",language)) }
        if let frameID { fields.append(("frame_id",String(frameID))) }
        let m = NativeMultipart(fields: fields, file: audio, name: "audio", filename: "question.m4a", mime: "audio/mp4")
        let r = request("sessions/\(session.id)/assistant/ask", method: "POST", token: session.token, body: m.data, contentType: m.contentType, timeout: 300)
        do {
            try Task.checkCancellation()
            var parser = NativeAnswerStream()
            if let streaming = transport as? HTTPLineTransport {
                let (response, lines) = try await streaming.lines(for: r)
                guard let http = response as? HTTPURLResponse else { throw NativeAPIError.invalidResponse }
                if !(200...299).contains(http.statusCode) {
                    var body = ""
                    for try await line in lines { body += line; if body.count > 4000 { break } }
                    throw NativeHTTPFailure(status: http.statusCode, detail: Self.detail(Data(body.utf8)))
                }
                for try await line in lines {
                    try Task.checkCancellation()
                    if let done = try await parser.feed(line, onPhrase: onPhrase) { return try Self.checked(done, mode: mode, frameID: frameID) }
                }
                throw NativeAPIError.invalidResponse     // the stream ended before the final answer
            }
            let (data, response) = try await transport.send(r)
            try Task.checkCancellation()
            guard let http = response as? HTTPURLResponse else { throw NativeAPIError.invalidResponse }
            guard (200...299).contains(http.statusCode) else { throw NativeHTTPFailure(status: http.statusCode, detail: Self.detail(data)) }
            guard data.count <= 16 * 1024 * 1024 else { throw NativeAPIError.invalidResponse }
            // A plain JSON answer (older backend or fixture) is accepted as one complete answer.
            if let plain = try? JSONDecoder().decode(NativeAnswer.self, from: data) { return try Self.checked((plain, nil), mode: mode, frameID: frameID) }
            for line in String(decoding: data, as: UTF8.self).split(separator: "\n") {
                if let done = try await parser.feed(String(line), onPhrase: onPhrase) { return try Self.checked(done, mode: mode, frameID: frameID) }
            }
            throw NativeAPIError.invalidResponse
        } catch { throw Self.mapped(error) }
    }
    private static func checked(_ value: (NativeAnswer, NativeStreamInfo?), mode: String, frameID: Int?) throws -> (NativeAnswer, NativeStreamInfo?) {
        guard provenanceValid(value.0, mode: mode, frameID: frameID) else { throw NativeAPIError.invalidResponse }
        return value
    }
    /// The backend's `detail` string (bounded); validation lists are reduced to an empty detail.
    static func detail(_ data: Data) -> String {
        struct Body: Decodable { let detail: String? }
        return String(((try? JSONDecoder().decode(Body.self, from: data))?.detail ?? "").prefix(500))
    }

    func prepare(session: NativeSession) async throws { _ = try await send(sessionRequest("prepare", session: session, method: "POST", timeout: 10)) }
    func prefetch(session: NativeSession) async throws { _ = try await send(sessionRequest("prefetch", session: session, method: "POST", timeout: 10)) }
    /// Changes the session (OCR, warnings, notices) language; true only when the server confirms the new value.
    func setLanguage(_ language: String, session: NativeSession) async throws -> Bool {
        struct Reply: Decodable { let language: String? }
        let body = try JSONEncoder().encode(["language": language])
        let reply = try await decode(Reply.self, request: sessionRequest("language", session: session, method: "POST", body: body,
                                                                         contentType: "application/json", timeout: 120))
        return reply.language == language
    }
    func frames(session: NativeSession, text: String = "") async throws -> [NativeStoredFrame] {
        var r = sessionRequest("frames", session: session)
        if !text.isEmpty, let url = r.url, var components = URLComponents(url: url, resolvingAgainstBaseURL: false) {
            components.queryItems = [URLQueryItem(name: "text", value: String(text.prefix(200)))]
            r.url = components.url
        }
        return try await decode([NativeStoredFrame].self, request: r)
    }
    func events(session: NativeSession) async throws -> [NativeEvent] { try await decode([NativeEvent].self, request: sessionRequest("events", session: session)) }
    func questions(session: NativeSession) async throws -> [NativeQuestionRecord] {
        try await decode([NativeQuestionRecord].self, request: sessionRequest("questions", session: session))
    }
    /// A stored frame's server-redacted JPEG (historical evidence only).
    func frameImage(_ id: Int, session: NativeSession) async throws -> Data {
        let data = try await send(sessionRequest("frames/\(id)/image", session: session))
        guard data.count >= 4, data.count <= 10 * 1024 * 1024, data.prefix(2) == Data([0xFF, 0xD8]) else { throw NativeAPIError.invalidResponse }
        return data
    }
    /// Server-made offline speech (Piper WAV) for a stored question, a recent alert or a fixed phrase.
    func serverSpeech(session: NativeSession, questionID: Int? = nil, alertID: Int? = nil, phrase: String? = nil,
                      natural: Bool = false, timeout: Double = 120) async throws -> Data {
        var body: [String: Any] = [:]
        if let questionID { body["question_id"] = questionID }
        if let alertID { body["alert_id"] = alertID }
        if let phrase { body["phrase"] = phrase }
        guard body.count == 1 else { throw NativeAPIError.invalidResponse }
        if natural { body["voice"] = "natural" }
        let data = try JSONSerialization.data(withJSONObject: body)
        let (wav, response) = try await exchange(sessionRequest("speech", session: session, method: "POST", body: data, contentType: "application/json", timeout: timeout))
        guard response.value(forHTTPHeaderField: "Content-Type")?.hasPrefix("audio/wav") == true, !wav.isEmpty, wav.count <= 8 * 1024 * 1024 else { throw NativeAPIError.invalidResponse }
        return wav
    }
    nonisolated static func date(_ text: String) -> Date? {
        let formatter = ISO8601DateFormatter(); formatter.formatOptions = [.withInternetDateTime,.withFractionalSeconds]
        if let value = formatter.date(from: text) ?? ISO8601DateFormatter().date(from: text) { return value }
        // Python isoformat with microseconds and an offset, e.g. 2026-11-25T12:00:00.123456+00:00.
        let trimmed = text.replacingOccurrences(of: #"\.(\d{3})\d+"#, with: ".$1", options: .regularExpression)
        return formatter.date(from: trimmed) ?? ISO8601DateFormatter().date(from: trimmed)
    }
}

/// NDJSON answer parser: `phrase` events are released at once, `answer` ends the stream, `error` throws.
struct NativeAnswerStream {
    private struct Event: Decodable {
        let type: String?; let index: Int?; let text: String?; let language: String?; let audio: String?
        let response: NativeAnswer?; let phrases: Int?; let complete: Bool?; let first_phrase_seconds: Double?
        let status: Int?; let detail: String?
    }
    private(set) var received = 0
    mutating func feed(_ line: String, onPhrase: @MainActor @Sendable (NativePhrase) -> Void) async throws -> (NativeAnswer, NativeStreamInfo?)? {
        received += line.utf8.count
        guard received <= 16 * 1024 * 1024 else { throw NativeAPIError.invalidResponse }
        let trimmed = line.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty else { return nil }
        guard let event = try? JSONDecoder().decode(Event.self, from: Data(trimmed.utf8)) else { throw NativeAPIError.invalidResponse }
        switch event.type {
        case "phrase":
            guard let text = event.text, !text.isEmpty, text.count <= 2000 else { return nil }
            let audio = event.audio.flatMap { $0.count < 12_000_000 ? Data(base64Encoded: $0) : nil }
            await onPhrase(NativePhrase(index: event.index ?? 0, text: text, language: event.language, audio: audio))
            return nil
        case "answer":
            guard let response = event.response else { throw NativeAPIError.invalidResponse }
            let audio = event.audio.flatMap { $0.count < 12_000_000 ? Data(base64Encoded: $0) : nil }
            return (response, NativeStreamInfo(complete: event.complete == true, phrases: event.phrases ?? 0, audio: audio,
                                               firstPhraseSeconds: event.first_phrase_seconds))
        case "error":
            throw NativeHTTPFailure(status: event.status ?? 503, detail: String((event.detail ?? "").prefix(500)))
        default:
            return nil
        }
    }
}

struct NativeMultipart: Sendable {
    let data: Data; let contentType: String
    init(fields: [(String,String)], file: Data, name: String, filename: String, mime: String, boundary: String = "WorldOutLoud-\(UUID().uuidString)") {
        var body = Data()
        for (key,value) in fields { body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(key)\"\r\n\r\n\(value)\r\n".utf8)) }
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"; filename=\"\(filename)\"\r\nContent-Type: \(mime)\r\n\r\n".utf8));body.append(file)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8));data = body;contentType = "multipart/form-data; boundary=\(boundary)"
    }
}

/// Fail closed: only the matching acknowledgment's redacted JPEG may be displayed.
enum NativePreview {
    static func decode(_ ack: NativeFrameAck) -> UIImage? {
        guard ack.privacy?.status == "redacted", let encoded = ack.preview else { return nil }
        return image(base64: encoded)
    }
    static func image(base64 encoded: String) -> UIImage? {
        guard encoded.count <= 600_000, let data = Data(base64Encoded: encoded), let image = UIImage(data: data),
              image.size.width > 0, image.size.height > 0, image.size.width * image.size.height <= 20_000_000 else { return nil }
        return image
    }
}

#if DEBUG && targetEnvironment(simulator)
/// Deterministic UI fixtures for `--native-live-test`: no real network, camera, models or AI.
struct NativeFixtureTransport: HTTPTransport {
    let scenario: String
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        let path = request.url!.path
        var status = 200
        var body = "{}"
        if path == "/health" { body = #"{"status":"ok"}"# }
        else if path == "/native/pair" {
            status = scenario == "locked" ? 429 : scenario == "expired" ? 401 : 200
            body = #"{"token":"fixture-only-abcdefghijklmnopqrstuvwxyz123456","expires_in":28800,"protocol":"1.0"}"#
        } else if path == "/native/session" && request.httpMethod == "POST" {
            status = 201;body = #"{"id":"00000000-0000-0000-0000-000000000001","token":"fixture-session-only-abcdefghijklmnopqrstuvwxyz123456","expires_at":"2099-01-01T00:00:00Z","protocol":"1.0"}"#
            if scenario == "session-expired" {
                let value = NativeSession(id: "00000000-0000-0000-0000-000000000001", token: "fixture-session-only-abcdefghijklmnopqrstuvwxyz123456",
                    expires_at: ISO8601DateFormatter().string(from: Date().addingTimeInterval(4)), protocol: "1.0")
                body = String(data: try JSONEncoder().encode(value), encoding: .utf8)!
            }
        } else if request.httpMethod == "DELETE" { status = 204;body = "" }
        else if path.hasSuffix("runtime") { body = #"{"qwen_loaded":null,"qwen_gpu_fraction":null,"whisper":null}"# }
        else if path.hasSuffix("/events") || path.hasSuffix("/questions") || path.hasSuffix("/frames") { body = "[]" }
        else if path.hasSuffix("/language") {
            let requested = (try? JSONSerialization.jsonObject(with: request.httpBody ?? Data()) as? [String: String])?["language"] ?? "en"
            body = "{\"language\":\"\(requested)\",\"ocr_enabled\":false}"
        }
        else if path.hasSuffix("/prepare") || path.hasSuffix("/prefetch") { status = 204;body = "" }
        else { body = #"{"expires_at":"2099-01-01T00:00:00Z","detector":"fixture","ocr_enabled":false,"model_readiness":"unknown","last_sequence":0}"# }
        return (Data(body.utf8),HTTPURLResponse(url:request.url!,statusCode:status,httpVersion:nil,headerFields:nil)!)
    }
}
#endif
