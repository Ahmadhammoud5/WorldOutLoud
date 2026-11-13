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
