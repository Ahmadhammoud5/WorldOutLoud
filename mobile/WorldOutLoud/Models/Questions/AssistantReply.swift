import Foundation

struct AssistantReply: Decodable, Equatable, Sendable {
    let question: String
    let language: String?
    let answer: String
    let speech_model: String
    let vision_model: String
    let transcription_seconds: Double
    let retrieval_seconds: Double
    let answering_seconds: Double
    let total_seconds: Double
    // Optional additive session provenance; legacy/snapshot responses still decode.
    var evidence_mode: String? = nil
    var evidence_source: String? = nil
    var frame_id: Int? = nil
    var sampled_at: String? = nil

    var isValid: Bool {
        [question, answer, speech_model, vision_model].allSatisfy {
            !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        } && question.unicodeScalars.count <= 2000
          && [transcription_seconds, retrieval_seconds, answering_seconds, total_seconds].allSatisfy { $0.isFinite && $0 >= 0 }
    }
}

enum AssistantAskError: Error, LocalizedError, Equatable {
    case missingMedia, notConfigured, expiredSnapshot, invalidAudio, invalidResponse, backend(Int)
    var errorDescription: String? {
        switch self {
        case .missingMedia: "Record and stop a camera voice question before sending."
        case .notConfigured: "Server not configured. Set an approved HTTPS address in Server Settings. No media was sent."
        case .expiredSnapshot: "This snapshot has expired. Record again to capture a fresh image and question."
        case .invalidAudio: "The local audio is missing or invalid. Please record again."
        case .invalidResponse: "The server returned an invalid or empty answer. You can retry while the recording is still valid."
        case .backend(let status):
            switch status {
            case 400: "HTTP 400: The server could not read the audio or image. Please record again."
            case 401, 403: "HTTP \(status): Access was denied. Ask the server administrator about access configuration."
            case 404: "HTTP 404: No visual evidence or endpoint was found. Check the server address or record again."
            case 413: "HTTP 413: Media exceeds the server or proxy limit. Each file must be at most 10 MiB; audio at most 60 seconds and images at most 20 megapixels."
            case 415: "HTTP 415: The server did not accept the media format. Record a new M4A/JPEG question."
            case 422: "HTTP 422: No usable spoken question or media was accepted. Speak clearly and record again."
            case 500: "HTTP 500: Speech processing failed. Retry, or ask the server administrator to check the backend."
            case 502: "HTTP 502: The AI service returned an invalid response. Retry or contact the server administrator."
            case 503: "HTTP 503: The speech or vision service is unavailable. Ask the administrator to check Whisper, Ollama and the model."
            case 504: "HTTP 504: Speech, retrieval or answering timed out. Retry when the server is ready."
            default: "HTTP \(status): The request failed. Check Server Settings and retry."
            }
        }
    }
}
