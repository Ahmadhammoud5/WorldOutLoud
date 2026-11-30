import Combine
import Foundation

@MainActor
final class BackendConfiguration: ObservableObject {
    @Published private(set) var baseURL: URL?
    @Published private(set) var revision = UUID()
    @Published private(set) var health: HealthState = .unconfigured
    private(set) var streamingCredentials: StreamingCredentials?
    @Published var useStreamEvidence = false {
        didSet { if oldValue != useStreamEvidence { revision = UUID() } }
    }
    @Published var useMemoryQuestions = false {
        didSet { if oldValue != useMemoryQuestions { revision = UUID() } }
    }
    var authorizedTransport: any HTTPTransport {
        if let streamingCredentials { return SessionHTTPTransport(credentials: streamingCredentials, underlying: transport) }
        return transport
    }
    private let store: any BackendURLStore
    let transport: any HTTPTransport
    private var task: Task<Void, Never>?

    init(store: any BackendURLStore = DefaultsBackendURLStore(), transport: any HTTPTransport = URLSessionTransport()) {
        self.store = store
        self.transport = transport
        if let text = store.savedURL, let url = try? Self.validate(text) {
            baseURL = url
            health = .configured
        }
    }
    deinit { task?.cancel() }

    nonisolated static func validate(_ text: String) throws -> URL {
        try BackendURLValidation.validate(text)
    }
    func save(_ text: String) throws {
        let url = try Self.validate(text)
        cancelCheck()
        baseURL = url
        streamingCredentials = nil
        store.savedURL = url.absoluteString
        revision = UUID()
        health = .configured
    }
    func clear() {
        cancelCheck()
        baseURL = nil
        streamingCredentials = nil
        store.savedURL = nil
        revision = UUID()
        health = .unconfigured
    }
    func testConnection() {
        guard health != .checking else { return }
        guard let baseURL else { health = .unconfigured; return }
        health = .checking
        let token = revision, client = HealthClient(transport: transport)
        task = Task { [weak self] in
            do {
                try await client.check(baseURL: baseURL)
                guard let self, self.revision == token, !Task.isCancelled else { return }
                self.health = .healthy
                self.task = nil
            } catch {
                guard let self, self.revision == token, !Task.isCancelled else { return }
                self.health = error is CancellationError ? .cancelled : .failed(error.localizedDescription)
                self.task = nil
            }
        }
    }
    func cancelCheck() {
        task?.cancel()
        task = nil
        if health == .checking { health = .cancelled }
    }
    func joinSession(id: String, token: String) throws {
        guard let baseURL, UUID(uuidString: id) != nil,
              token.count >= 32, token.count <= 128,
              token.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || "-_".contains($0)) }) else {
            throw HealthError.invalidURL
        }
        streamingCredentials = StreamingCredentials(origin: baseURL, sessionID: id.lowercased(), token: token)
        revision = UUID()
    }
    func leaveSession() { streamingCredentials = nil; revision = UUID() }
}
