import Combine
import Foundation
import Darwin

protocol BackendURLStore: AnyObject {
    var savedURL: String? { get set }
}
final class DefaultsBackendURLStore: BackendURLStore {
    private let defaults: UserDefaults
    init(_ defaults: UserDefaults = .standard) { self.defaults = defaults }
    var savedURL: String? {
        get { defaults.string(forKey: "backendBaseURL") }
        set { if let newValue { defaults.set(newValue, forKey: "backendBaseURL") }
              else { defaults.removeObject(forKey: "backendBaseURL") } }
    }
}
final class MemoryBackendURLStore: BackendURLStore { var savedURL: String? }

enum HealthState: Equatable {
    case unconfigured, configured, checking, healthy, failed(String), cancelled
    var message: String {
        switch self {
        case .unconfigured: "No server configured."
        case .configured: "Configured. Connection has not been tested."
        case .checking: "Checking server…"
        case .healthy: "Server Reachable. AI model readiness has not been checked."
        case .failed(let message): message
        case .cancelled: "Connection test cancelled."
        }
    }
}

enum HealthError: Error, LocalizedError {
    case invalidURL, server, response, unexpected, timeout, network, dns, tls
    var errorDescription: String? {
        switch self {
        case .invalidURL: "Enter an HTTPS server URL with a host and optional port only. No credentials, path, query or fragment."
        case .server: "The server returned an HTTP error. Check the backend and try again."
        case .response: "The server returned a malformed health response."
        case .unexpected: "The server did not report status ok."
        case .timeout: "Connection test timed out."
        case .dns: "The server name could not be found. Check the hostname and DNS connection."
        case .tls: "HTTPS verification failed. Ask the server administrator to check certificate trust, hostname and expiry."
        case .network: "Could not connect. Check the address, network and HTTPS certificate."
        }
    }
}

struct HealthClient: Sendable {
    let transport: any HTTPTransport
    func check(baseURL: URL) async throws {
        var request = URLRequest(url: baseURL.appendingPathComponent("health"))
        request.httpMethod = "GET"
        request.timeoutInterval = 10
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        try Task.checkCancellation()
        let result: (Data, URLResponse)
        do { result = try await transport.send(request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError {
            if error.code == .cancelled { throw CancellationError() }
            switch error.code {
            case .timedOut: throw HealthError.timeout
            case .cannotFindHost, .dnsLookupFailed: throw HealthError.dns
            case .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
                 .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid,
                 .clientCertificateRejected, .clientCertificateRequired, .appTransportSecurityRequiresSecureConnection:
                throw HealthError.tls
            default: throw HealthError.network
            }
        } catch { throw HealthError.network }
        try Task.checkCancellation()
        guard let response = result.1 as? HTTPURLResponse else { throw HealthError.response }
        guard response.statusCode == 200 else { throw HealthError.server }
        struct Reply: Decodable { let status: String }
        guard let reply = try? JSONDecoder().decode(Reply.self, from: result.0) else { throw HealthError.response }
        guard reply.status == "ok" else { throw HealthError.unexpected }
    }
}

@MainActor
final class BackendConfiguration: ObservableObject {
    @Published private(set) var baseURL: URL?
    @Published private(set) var revision = UUID()
    @Published private(set) var health: HealthState = .unconfigured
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
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.hasSuffix(":"), !text.contains("\\"), !text.contains("%"), !text.contains(where: { $0.isWhitespace }),
              var parts = URLComponents(string: text), parts.scheme?.lowercased() == "https",
              let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              parts.port == nil || (1...65535).contains(parts.port!) else { throw HealthError.invalidURL }
        guard host.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || ".-:[]".contains($0)) }),
              !host.hasPrefix("."), !host.hasSuffix("."), !host.contains("..") else { throw HealthError.invalidURL }
        if host.contains(":") {
            var address = in6_addr()
            let literal = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
            guard inet_pton(AF_INET6, literal, &address) == 1 else { throw HealthError.invalidURL }
        } else {
            guard host.count <= 253, host.split(separator: ".").allSatisfy({ label in
                label.count <= 63 && label.first?.isLetterOrNumber == true && label.last?.isLetterOrNumber == true
            }) else { throw HealthError.invalidURL }
        }
        parts.scheme = "https"
        parts.host = host.lowercased()
        parts.path = ""
        if parts.port == 443 { parts.port = nil }
        guard let url = parts.url else { throw HealthError.invalidURL }
        return url
    }
    func save(_ text: String) throws {
        let url = try Self.validate(text)
        cancelCheck()
        baseURL = url
        store.savedURL = url.absoluteString
        revision = UUID()
        health = .configured
    }
    func clear() {
        cancelCheck()
        baseURL = nil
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
}

private extension Character {
    var isLetterOrNumber: Bool { isLetter || isNumber }
}

@MainActor
struct ConfiguredAskService: AskServing {
    let configuration: BackendConfiguration
    func ask(frame: CameraFrame, question: String) async throws -> AskReply {
        let token = configuration.revision
        let client = AskAPIClient(baseURL: configuration.baseURL, transport: configuration.transport)
        let task = Task { try await client.ask(frame: frame, question: question) }
        let subscription = configuration.$revision.dropFirst().sink { _ in task.cancel() }
        defer { subscription.cancel() }
        return try await withTaskCancellationHandler {
            let reply = try await task.value
            guard configuration.revision == token else { throw CancellationError() }
            return reply
        } onCancel: { task.cancel() }
    }
}
