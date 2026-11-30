import Foundation

/// Internal application boundary, not an endpoint or wire protocol. Implementations
/// must cooperate with cancellation, bound connect/send I/O, and finish disconnect
/// within a bounded time even when the calling task has been cancelled. One worker
/// calls these serially; send returning means delivery according to that transport.
protocol FrameStreamingTransport: Sendable {
    func connect() async throws
    func send(_ frame: StreamingFrame) async throws
    func disconnect() async
}

enum FrameStreamingError: Error { case connection, delivery }

/// Memory-only capability, provisioned by the consenting session operator.
struct StreamingCredentials: Sendable {
    let origin: URL
    let sessionID: String
    let token: String
}

/// Protocol v1: one HTTPS multipart upload per sampled JPEG; no retry backlog.
actor HTTPSFrameStreamingTransport: FrameStreamingTransport {
    private let credentials: StreamingCredentials
    private let transport: any HTTPTransport
    private var connected = false
    init(credentials: StreamingCredentials, transport: any HTTPTransport = URLSessionTransport()) {
        self.credentials = credentials; self.transport = transport
    }
    func connect() async throws {
        try Task.checkCancellation()
        guard (try? BackendURLValidation.validate(credentials.origin.absoluteString)) != nil,
              UUID(uuidString: credentials.sessionID) != nil else { throw FrameStreamingError.connection }
        var request = URLRequest(url: credentials.origin.appendingPathComponent("sessions/\(credentials.sessionID)"))
        request.timeoutInterval = 15
        request.setValue("Bearer \(credentials.token)", forHTTPHeaderField: "Authorization")
        let (data, response) = try await transport.send(request)
        struct Status: Decodable { let `protocol`: String }
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              (try? JSONDecoder().decode(Status.self, from: data).protocol) == "1.0" else { throw FrameStreamingError.connection }
        try Task.checkCancellation()
        connected = true
    }
    func send(_ frame: StreamingFrame) async throws {
        guard connected else { throw FrameStreamingError.connection }
        try Task.checkCancellation()
        let boundary = "WorldOutLoud-\(UUID().uuidString)"
        var body = Data()
        for (name, value) in [("sequence", String(frame.sequence)),
                              ("sampled_at", String(frame.image.receivedAt.timeIntervalSince1970))] {
            body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n".utf8))
        }
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"image\"; filename=\"frame.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8))
        body.append(frame.image.jpegData)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        var request = URLRequest(url: credentials.origin.appendingPathComponent("sessions/\(credentials.sessionID)/frames"))
        request.httpMethod = "POST"; request.timeoutInterval = 120; request.httpBody = body
        request.setValue("Bearer \(credentials.token)", forHTTPHeaderField: "Authorization")
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        let (data, response) = try await transport.send(request)
        try Task.checkCancellation()
        // Busy means this sample was dropped. The pump reads the newest slot next.
        if (response as? HTTPURLResponse)?.statusCode == 429 { return }
        struct Ack: Decodable { let sequence: UInt64; let acknowledgment: String; let stored: Bool }
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              let ack = try? JSONDecoder().decode(Ack.self, from: data),
              ack.sequence == frame.sequence, ack.acknowledgment == "processed" else { throw FrameStreamingError.delivery }
    }
    func disconnect() async {
        // Stop transmission immediately; session remains available for review until
        // explicit operator deletion or its fixed expiry. No network cleanup task.
        connected = false
    }
}

/// No sockets, URLs, files or image storage. Only bounded, non-image receipts.
actor MockFrameStreamingTransport: FrameStreamingTransport {
    struct Receipt: Equatable, Sendable {
        let sequence: UInt64
        let byteCount: Int
        let width: Int
        let height: Int
    }
    struct Configuration: Sendable {
        var connectDelay: Duration = .milliseconds(300)
        var sendDelay: Duration = .milliseconds(100)
        var failConnect = false
        var failAfterDeliveries: UInt64? = nil
    }
    private let configuration: Configuration
    private(set) var isConnected = false
    private(set) var delivered: UInt64 = 0
    private(set) var receipts: [Receipt] = [] // Latest 64; never JPEG bytes.
    private(set) var disconnects = 0

    init(configuration: Configuration = Configuration()) { self.configuration = configuration }
    func connect() async throws {
        try Task.checkCancellation()
        try await Task.sleep(for: configuration.connectDelay)
        try Task.checkCancellation()
        guard !configuration.failConnect else { throw FrameStreamingError.connection }
        isConnected = true
    }
    func send(_ frame: StreamingFrame) async throws {
        try Task.checkCancellation()
        guard isConnected else { throw FrameStreamingError.connection }
        let receipt = Receipt(sequence: frame.sequence, byteCount: frame.image.jpegData.count,
                              width: frame.image.width, height: frame.image.height)
        try await Task.sleep(for: configuration.sendDelay)
        try Task.checkCancellation()
        if let limit = configuration.failAfterDeliveries, delivered >= limit { throw FrameStreamingError.delivery }
        delivered += 1
        receipts.append(receipt)
        if receipts.count > 64 { receipts.removeFirst(receipts.count - 64) }
    }
    func disconnect() async {
        // Bounded cleanup is independent of cancellation of the sending task.
        // This detached timer simulates closing; it performs no I/O or capture.
        await Task.detached { try? await Task.sleep(for: .milliseconds(150)) }.value
        isConnected = false
        disconnects += 1
    }
}
