import Foundation

protocol AssistantServing: Sendable {
    func ask(_ draft: CameraVoiceQuestion) async throws -> AssistantReply
}

struct AssistantAPIClient: AssistantServing {
    // Local draft policy, not a backend capture-time contract. Capture is already
    // checked against the five-second policy at Record; allow time for speech/retry.
    static let maxDraftAge: TimeInterval = 120
    let baseURL: URL?
    let transport: any HTTPTransport
    let now: @Sendable () -> Date
    let useStreamEvidence: Bool
    let automaticMemory: Bool

    init(baseURL: URL?, transport: any HTTPTransport = URLSessionTransport(),
         now: @escaping @Sendable () -> Date = { Date() }, useStreamEvidence: Bool = false, automaticMemory: Bool = false) {
        self.baseURL = baseURL; self.transport = transport; self.now = now; self.useStreamEvidence = useStreamEvidence; self.automaticMemory = automaticMemory
    }

    nonisolated func ask(_ draft: CameraVoiceQuestion) async throws -> AssistantReply {
        try Task.checkCancellation()
        guard let baseURL, let origin = try? BackendConfiguration.validate(baseURL.absoluteString) else {
            throw AssistantAskError.notConfigured
        }
        let request = try await AssistantMediaPreparation.shared.request(draft, origin: origin, now: now, includeImage: !useStreamEvidence, automaticMemory: automaticMemory)
        // Cancellation/expiry can occur while returning from the preparation actor.
        try Task.checkCancellation()
        let age = now().timeIntervalSince(draft.snapshot.receivedAt)
        guard age.isFinite, age >= 0, age <= Self.maxDraftAge else { throw AssistantAskError.expiredSnapshot }
        let result: (Data, URLResponse)
        do { result = try await transport.send(request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError {
            switch error.code {
            case .cancelled: throw CancellationError()
            case .timedOut: throw AskError.timeout
            case .cannotFindHost, .dnsLookupFailed: throw AskError.dns
            case .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
                 .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid,
                 .clientCertificateRejected, .clientCertificateRequired, .appTransportSecurityRequiresSecureConnection:
                throw AskError.tls
            default: throw AskError.network
            }
        } catch { throw AskError.network }
        try Task.checkCancellation()
        guard let response = result.1 as? HTTPURLResponse else { throw AssistantAskError.invalidResponse }
        guard response.statusCode == 200 else { throw AssistantAskError.backend(response.statusCode) }
        guard let reply = try? JSONDecoder().decode(AssistantReply.self, from: result.0), reply.isValid else {
            throw AssistantAskError.invalidResponse
        }
        return reply
    }

    static func multipart(audio: Data, jpeg: Data, boundary: String, includeImage: Bool = true, automaticMemory: Bool = false) -> Data {
        var body = Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"question.m4a\"\r\nContent-Type: audio/mp4\r\n\r\n".utf8)
        body.append(audio)
        if includeImage {
            body.append(Data("\r\n--\(boundary)\r\nContent-Disposition: form-data; name=\"image\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8))
            body.append(jpeg)
        }
        if !includeImage && automaticMemory {
            body.append(Data("\r\n--\(boundary)\r\nContent-Disposition: form-data; name=\"mode\"\r\n\r\nauto".utf8))
        }
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        return body
    }
}

// Serialize bounded file decoding/body preparation off the main actor. This actor
// stores no media between calls; cancellation is checked before any upload.
private actor AssistantMediaPreparation {
    static let shared = AssistantMediaPreparation()
    func request(_ draft: CameraVoiceQuestion, origin: URL, now: @Sendable () -> Date, includeImage: Bool = true, automaticMemory: Bool = false) throws -> URLRequest {
        try Task.checkCancellation()
        try validateSnapshot(draft.snapshot, now: now)
        let audio: Data
        do {
            guard draft.audio.mimeType == "audio/mp4", draft.audio.fileURL.isFileURL else { throw AssistantAskError.invalidAudio }
            let validated = try AudioRecordingLimits.validate(draft.audio.fileURL)
            guard validated.duration == draft.audio.duration, validated.sizeBytes == draft.audio.sizeBytes else {
                throw AssistantAskError.invalidAudio
            }
            let handle = try FileHandle(forReadingFrom: validated.fileURL)
            defer { try? handle.close() }
            var bytes = Data()
            while let chunk = try handle.read(upToCount: min(65_536, AudioRecordingLimits.maxBytes + 1 - bytes.count)), !chunk.isEmpty {
                try Task.checkCancellation()
                bytes.append(chunk)
                guard bytes.count <= AudioRecordingLimits.maxBytes else { throw VoiceError.size }
            }
            guard bytes.count == validated.sizeBytes else { throw AssistantAskError.invalidAudio }
            audio = bytes
        } catch is CancellationError { throw CancellationError() }
        catch let error as VoiceError { throw error }
        catch { throw AssistantAskError.invalidAudio }
        let boundary = "WorldOutLoud-\(UUID().uuidString)"
        var request = URLRequest(url: origin.appendingPathComponent("assistant/ask"))
        request.httpMethod = "POST"
        request.timeoutInterval = 300
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = AssistantAPIClient.multipart(audio: audio, jpeg: draft.snapshot.jpegData, boundary: boundary, includeImage: includeImage, automaticMemory: automaticMemory)
        try Task.checkCancellation()
        try validateSnapshot(draft.snapshot, now: now) // Reject expiration during preparation.
        return request
    }

    private func validateSnapshot(_ frame: CameraFrame, now: @Sendable () -> Date) throws {
        let age = now().timeIntervalSince(frame.receivedAt)
        guard age.isFinite, age >= 0, age <= AssistantAPIClient.maxDraftAge else { throw AssistantAskError.expiredSnapshot }
        try SnapshotValidation.image(frame)
    }

}
