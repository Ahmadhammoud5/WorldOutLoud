import Foundation

struct AskReply: Decodable, Equatable, Sendable {
    let answer: String
    let model: String
}

enum AskError: Error, LocalizedError, Equatable {
    case question, missingFrame, staleFrame, imageSize, pixels, invalidImage, notConfigured
    case backend(Int, String), invalidResponse, network, timeout, dns, tls
    var errorDescription: String? {
        switch self {
        case .question: "Enter a question between 1 and 2,000 characters."
        case .missingFrame: "No camera frame is available. Return to the camera and try again."
        case .staleFrame: "The camera frame is too old. Return to the camera and try again."
        case .imageSize: "The image must be at most 10 MiB."
        case .pixels: "The image must be at most 20 megapixels."
        case .invalidImage: "The camera image is invalid. Capture a new frame."
        case .notConfigured: "Server not configured. No image was sent."
        case let .backend(status, message): "HTTP \(status): \(message)"
        case .invalidResponse: "The server returned an invalid response."
        case .dns: "The server name could not be found. Check the hostname in Server Settings."
        case .tls: "A secure connection could not be established. Ask the server administrator to check the HTTPS certificate."
        case .network: "Could not reach the server. Check the connection and try again."
        case .timeout: "The request timed out. Try again when the server is ready."
        }
    }
}
