import Foundation

protocol AskServing: Sendable {
    func ask(frame: CameraFrame, question: String) async throws -> AskReply
}
struct AskAPIClient: AskServing {
    let baseURL: URL? // Resolved from the saved configuration for each explicit Ask.
    let transport: any HTTPTransport
    let now: @Sendable () -> Date

    init(baseURL: URL? = nil, transport: any HTTPTransport = URLSessionTransport(),
         now: @escaping @Sendable () -> Date = { Date() }) {
        self.baseURL = baseURL
        self.transport = transport
        self.now = now
    }

    func ask(frame: CameraFrame, question: String) async throws -> AskReply {
        let question = try SnapshotValidation.question(question)
        try SnapshotValidation.frame(frame, now: now())
        guard let baseURL, baseURL.scheme == "https", baseURL.host != nil,
              baseURL.user == nil, baseURL.password == nil,
              baseURL.query == nil, baseURL.fragment == nil else { throw AskError.notConfigured }
        let boundary = "WorldOutLoud-\(UUID().uuidString)"
        var request = URLRequest(url: baseURL.appendingPathComponent("ask"))
        request.httpMethod = "POST"
        request.timeoutInterval = 300
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = Self.multipart(jpeg: frame.jpegData, question: question, boundary: boundary)
        try Task.checkCancellation()
        // Recheck age after preparation, immediately before handing off the upload.
        try SnapshotValidation.frame(frame, now: now())
        let data: Data
        let response: URLResponse
        do { (data, response) = try await transport.send(request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError {
            if error.code == .cancelled { throw CancellationError() }
            switch error.code {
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
        guard let http = response as? HTTPURLResponse else { throw AskError.invalidResponse }
        guard http.statusCode == 200 else {
            throw AskError.backend(http.statusCode, Self.errorMessage(status: http.statusCode))
        }
        guard let reply = try? JSONDecoder().decode(AskReply.self, from: data),
              !reply.answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              !reply.model.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw AskError.invalidResponse }
        return reply
    }

    static func multipart(jpeg: Data, question: String, boundary: String) -> Data {
        var body = Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"image\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8)
        body.append(jpeg)
        body.append(Data("\r\n--\(boundary)\r\nContent-Disposition: form-data; name=\"question\"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n\(question)\r\n--\(boundary)--\r\n".utf8))
        return body
    }

    // Fixed messages avoid exposing proxy HTML, echoed questions or private server details.
    static func errorMessage(status: Int) -> String {
        switch status {
        case 400: "The image could not be read. Return to the camera and try a new snapshot."
        case 404: "The Ask endpoint was not found. Check the server address in Server Settings."
        case 413: "The image is too large. Try a new snapshot; the limit is 10 MiB and 20 megapixels."
        case 415: "The server did not accept the JPEG. Capture a new snapshot."
        case 422: "The server rejected the image or question. Check your question and capture a new snapshot."
        case 500: "The server could not answer. Try again; if this continues, contact the server administrator."
        case 502: "The AI service returned an invalid response. Ask the server administrator to check it."
        case 503: "The AI service is unavailable. Ask the server administrator to check that Ollama and the model are ready."
        case 504: "The AI service timed out. Try again when the server is ready."
        case 401, 403: "The server denied access. Ask the server administrator about access configuration."
        default: "The request failed. Check Server Settings and try again."
        }
    }
}
