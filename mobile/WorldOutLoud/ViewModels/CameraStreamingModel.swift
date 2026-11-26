import Combine
import Foundation

enum CameraStreamingState: String { case idle, connecting, streaming, stopping, failed }

@MainActor
final class CameraStreamingModel: ObservableObject {
    typealias TransportFactory = @MainActor () -> any FrameStreamingTransport
    @Published private(set) var state: CameraStreamingState = .idle
    @Published private(set) var delivered: UInt64 = 0
    @Published private(set) var dropped: UInt64 = 0
    @Published private(set) var errorMessage: String?
    @Published private(set) var cameraAvailable = false
    let usesSyntheticFrames: Bool
    private let source: any CameraFrameSource
    private var factory: TransportFactory?
    @Published private(set) var isNetworkTransport = false
    private let uptime: @Sendable () -> TimeInterval
    private let pollInterval: Duration
    private let permission: @MainActor () -> Bool
    private var task: Task<Void, Never>?
    private var generation = 0
    private var configurationSubscription: AnyCancellable?

    var isDevelopmentMock: Bool { factory != nil && !isNetworkTransport }
    var canStart: Bool { factory != nil && cameraAvailable && permission() && task == nil && (state == .idle || state == .failed) }
    var canStop: Bool { state == .connecting || state == .streaming }
    var statusText: String {
        if isNetworkTransport { return "HTTPS camera sender: \(state.rawValue)" }
        guard isDevelopmentMock else { return "Network streaming unavailable" }
        switch state {
        case .idle: return "Mock idle"
        case .connecting: return "Mock connecting"
        case .streaming: return "Mock streaming — no network"
        case .stopping: return "Mock stopping"
        case .failed: return "Mock failed"
        }
    }

    init(source: any CameraFrameSource, transportFactory: TransportFactory? = nil,
         usesSyntheticFrames: Bool = false,
         uptime: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
         pollInterval: Duration = .milliseconds(100),
         permission: @escaping @MainActor () -> Bool = { true }) {
        self.source = source; factory = transportFactory; self.usesSyntheticFrames = usesSyntheticFrames
        self.uptime = uptime; self.pollInterval = max(pollInterval, .milliseconds(1)); self.permission = permission
    }
    deinit { task?.cancel() }

    func observe(configuration: BackendConfiguration) {
        configurationSubscription?.cancel()
        func configure() {
            guard !isDevelopmentMock else { return }
            if let credentials = configuration.streamingCredentials {
                factory = { HTTPSFrameStreamingTransport(credentials: credentials) }
                isNetworkTransport = true
            } else { factory = nil; isNetworkTransport = false }
        }
        configure()
        configurationSubscription = configuration.$revision.dropFirst().sink { [weak self] _ in
            self?.stop()
            guard let self, !self.isDevelopmentMock else { return }
            if let credentials = configuration.streamingCredentials {
                self.factory = { HTTPSFrameStreamingTransport(credentials: credentials) }; self.isNetworkTransport = true
            } else { self.factory = nil; self.isNetworkTransport = false }
        }
    }
    func cameraStatusChanged(_ status: CameraStatus) {
        cameraAvailable = status == .running || (usesSyntheticFrames && status == .simulator)
        if !cameraAvailable { stop() }
    }
    func start() {
        guard task == nil, state == .idle || state == .failed else { return }
        guard let factory else {
            errorMessage = "A streaming backend contract has not been verified. No frames were sent."
            state = .failed; return
        }
        guard cameraAvailable, permission() else {
            errorMessage = "An authorized, running local camera is required. No frames were sent."
            state = .failed; return
        }
        let startedAt = uptime()
        guard startedAt.isFinite else { state = .failed; errorMessage = "The local camera clock is unavailable."; return }
        generation += 1
        let token = generation, source = source, transport = factory(), clock = uptime, interval = pollInterval
        let baseline = source.latestStreamingFrame?.sequence
        errorMessage = nil; delivered = 0; dropped = 0; state = .connecting
        // The worker owns values, not the model. Deinit can cancel an idle/send wait.
        let allowed: @MainActor () -> Bool = { [weak self] in
            guard let self else { return false }
            return self.cameraAvailable && self.permission()
        }
        let report: @MainActor (Event) -> Void = { [weak self] event in
            guard let self, self.generation == token else { return }
            switch event {
            case .connected: if self.state != .stopping { self.state = .streaming }
            case .counts(let sent, let skipped): self.delivered = sent; self.dropped = skipped
            case .stopping: self.state = .stopping
            case .finished(let failed):
                self.task = nil
                self.state = failed ? .failed : .idle
                self.errorMessage = failed ? (self.isNetworkTransport ? "Streaming failed. Check session expiry, server connection and clock synchronization, then start explicitly." : "The development mock could not stream. Retry to start a new mock session.") : nil
            }
        }
        task = Task {
            await Self.run(source: source, transport: transport, startedAt: startedAt, baseline: baseline,
                           uptime: clock, interval: interval, allowed: allowed, report: report)
        }
    }
    func stop() {
        guard let task else { return }
        state = .stopping
        task.cancel()
    }
    func leaveCamera() { stop() }
    func becameInactive() { stop() }

    private enum Event {
        case connected, counts(UInt64, UInt64), stopping, finished(Bool)
    }
    private static func run(source: any CameraFrameSource, transport: any FrameStreamingTransport,
                            startedAt: TimeInterval, baseline: UInt64?, uptime: @Sendable () -> TimeInterval,
                            interval: Duration, allowed: @MainActor () -> Bool,
                            report: @MainActor (Event) -> Void) async {
        var failed = false, sent: UInt64 = 0, skipped: UInt64 = 0
        var lastSequence = baseline
        do {
            try Task.checkCancellation()
            guard allowed() else { throw CancellationError() }
            try await transport.connect()
            try Task.checkCancellation()
            guard allowed() else { throw CancellationError() }
            report(.connected)
            while true {
                try Task.checkCancellation()
                guard allowed() else { throw CancellationError() }
                if let sample = source.latestStreamingFrame,
                   (lastSequence.map { sample.sequence > $0 } ?? true) {
                    if let previous = lastSequence { skipped += sample.sequence - previous - 1 }
                    lastSequence = sample.sequence
                    let age = uptime() - sample.capturedUptime
                    let image = sample.image
                    // Local bounds, not a negotiated streaming API. No decoding,
                    // encoding or blocking I/O runs on this main-actor pump.
                    if age.isFinite, age >= 0, age <= 2, sample.capturedUptime >= startedAt,
                       !image.jpegData.isEmpty, image.jpegData.count <= SnapshotValidation.maxBytes,
                       image.width > 0, image.height > 0,
                       image.width <= SnapshotValidation.maxPixels / image.height {
                        try Task.checkCancellation()
                        try await transport.send(sample) // Backpressure: exactly one send in flight.
                        try Task.checkCancellation()
                        sent += 1
                    } else { skipped += 1 }
                    report(.counts(sent, skipped))
                }
                // No frame tasks/queue. While send waits, capture overwrites its
                // existing latest slot; next iteration reads only that newest sample.
                try await Task.sleep(for: interval)
            }
        } catch { failed = !(error is CancellationError) && !Task.isCancelled }
        report(.stopping)
        await transport.disconnect()
        report(.finished(failed && !Task.isCancelled))
    }
}
