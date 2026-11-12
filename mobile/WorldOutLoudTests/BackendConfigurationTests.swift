import Foundation
import CoreImage
import XCTest
@testable import WorldOutLoud

private actor ServerTransport: HTTPTransport {
    var requests: [URLRequest] = []
    let status: Int
    let json: String
    let failure: URLError.Code?
    let delay: Bool
    init(status: Int = 200, json: String = #"{"status":"ok"}"#, failure: URLError.Code? = nil, delay: Bool = false) {
        self.status = status; self.json = json; self.failure = failure; self.delay = delay
    }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        if delay { try await Task.sleep(for: .seconds(30)) }
        if let failure { throw URLError(failure) }
        return (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
}

private final class HealthURLProtocol: URLProtocol, @unchecked Sendable {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(#"{"status":"ok"}"#.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

final class BackendConfigurationTests: XCTestCase {
    func testValidURLsNormalize() throws {
        for input in ["https://backend.example", "https://backend.example/", " HTTPS://BACKEND.EXAMPLE:443/ "] {
            XCTAssertEqual(try BackendConfiguration.validate(input).absoluteString, "https://backend.example")
        }
        XCTAssertEqual(try BackendConfiguration.validate("https://backend.example:8443/").port, 8443)
        XCTAssertEqual(try BackendConfiguration.validate("https://[2001:db8::1]:8443/").port, 8443)
    }
    func testInvalidURLs() {
        for input in ["", "backend.example", "http://backend.example", "ftp://backend.example", "https://", "https://user:password@backend.example", "https://backend.example/#", "https://backend.example?", "https://backend.example/api", "https://backend.example//", "https://backend.example/%2e", "https://bad host", "https://backend.example:0", "https://backend.example:65536", "https://backend.example\\evil", "https://a..example", "https://-bad.example", "https://bad-.example", "https://backend.example:"] {
            XCTAssertThrowsError(try BackendConfiguration.validate(input), input)
        }
    }
    @MainActor
    func testPersistenceReplacementClearAndNoStartupRequest() async throws {
        let suite = "WorldOutLoudTests-\(UUID())"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let transport = ServerTransport(), store = DefaultsBackendURLStore(defaults)
        let config = BackendConfiguration(store: store, transport: transport)
        XCTAssertNil(config.baseURL)
        XCTAssertEqual(config.health, .unconfigured)
        try config.save("https://one.example/")
        let old = config.revision
        XCTAssertEqual(BackendConfiguration(store: store).baseURL?.host, "one.example")
        try config.save("https://two.example")
        XCTAssertNotEqual(config.revision, old)
        XCTAssertEqual(store.savedURL, "https://two.example")
        XCTAssertThrowsError(try config.save("http://bad.example"))
        XCTAssertEqual(config.baseURL?.host, "two.example")
        config.clear()
        XCTAssertNil(store.savedURL)
        XCTAssertNil(BackendConfiguration(store: store).baseURL)
        let requests = await transport.requests
        XCTAssertTrue(requests.isEmpty)
    }
    @MainActor
    func testInvalidPersistedURLIsNotUsed() {
        let store = MemoryBackendURLStore(); store.savedURL = "http://bad.example"
        XCTAssertNil(BackendConfiguration(store: store).baseURL)
    }
    func testHealthRequestContainsNoMediaAndDecodesOK() async throws {
        let transport = ServerTransport()
        try await HealthClient(transport: transport).check(baseURL: URL(string: "https://backend.example")!)
        let requests = await transport.requests
        let request = try XCTUnwrap(requests.first)
        XCTAssertEqual(request.url?.absoluteString, "https://backend.example/health")
        XCTAssertEqual(request.httpMethod, "GET")
        XCTAssertEqual(request.timeoutInterval, 10)
        XCTAssertNil(request.httpBody)
        XCTAssertNil(request.httpBodyStream)
        XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
        XCTAssertEqual(request.value(forHTTPHeaderField: "Accept"), "application/json")
    }
    func testHealthMalformedUnexpectedAndHTTPFailures() async {
        for transport in [ServerTransport(status: 503), ServerTransport(json: "not JSON"), ServerTransport(json: "{}"), ServerTransport(json: #"{"status":42}"#), ServerTransport(json: #"{"status":"ready"}"#)] {
            do { try await HealthClient(transport: transport).check(baseURL: URL(string: "https://backend.example")!); XCTFail() }
            catch { XCTAssertTrue(error is HealthError) }
        }
    }
    func testHealthNetworkTimeoutDNSAndTLSFailures() async {
        for (code, expected) in [(URLError.Code.timedOut, HealthError.timeout),
                                 (.notConnectedToInternet, .network), (.networkConnectionLost, .network),
                                 (.cannotFindHost, .dns), (.dnsLookupFailed, .dns),
                                 (.secureConnectionFailed, .tls), (.serverCertificateUntrusted, .tls)] {
            do { try await HealthClient(transport: ServerTransport(failure: code)).check(baseURL: URL(string: "https://backend.example")!); XCTFail() }
            catch { XCTAssertEqual(error.localizedDescription, expected.localizedDescription) }
        }
    }
    func testEveryRequestedHealthHTTPFailureAndCancellation() async {
        for status in [400, 404, 413, 415, 422, 500, 502, 503, 504] {
            do { try await HealthClient(transport: ServerTransport(status: status)).check(baseURL: URL(string: "https://backend.example")!); XCTFail() }
            catch { XCTAssertEqual(error.localizedDescription, HealthError.server.localizedDescription) }
        }
        do { try await HealthClient(transport: ServerTransport(failure: .cancelled)).check(baseURL: URL(string: "https://backend.example")!); XCTFail() }
        catch { XCTAssertTrue(error is CancellationError) }
        let transport = ServerTransport()
        let cancelled = Task {
            withUnsafeCurrentTask { $0?.cancel() }
            try await HealthClient(transport: transport).check(baseURL: URL(string: "https://backend.example")!)
        }
        do { try await cancelled.value; XCTFail() }
        catch { XCTAssertTrue(error is CancellationError) }
        let requests = await transport.requests
        XCTAssertTrue(requests.isEmpty)
    }

    func testHealthURLSessionInterception() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [HealthURLProtocol.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        try await HealthClient(transport: URLSessionTransport(session: session)).check(baseURL: URL(string: "https://backend.example")!)
    }
    @MainActor
    func testHealthDuplicateCancellationAndReplacement() async throws {
        let transport = ServerTransport(delay: true), config = BackendConfiguration(store: MemoryBackendURLStore(), transport: ServerTransport())
        config.testConnection()
        XCTAssertEqual(config.health, .unconfigured)
        let pending = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
        try pending.save("https://one.example")
        pending.testConnection(); pending.testConnection()
        try await Task.sleep(for: .milliseconds(30))
        let count = await transport.requests.count
        XCTAssertEqual(count, 1)
        pending.cancelCheck()
        XCTAssertEqual(pending.health, .cancelled)
        try pending.save("https://two.example")
        try await Task.sleep(for: .milliseconds(30))
        XCTAssertEqual(pending.health, .configured)
        pending.testConnection(); pending.clear()
        try await Task.sleep(for: .milliseconds(30))
        XCTAssertEqual(pending.health, .unconfigured)
    }
    @MainActor
    func testHealthSuccessAndFailedState() async throws {
        for (transport, expected) in [(ServerTransport(), true), (ServerTransport(status: 502), false)] {
            let config = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
            try config.save("https://backend.example")
            config.testConnection()
            for _ in 0..<50 where config.health == .checking { try await Task.sleep(for: .milliseconds(10)) }
            if expected { XCTAssertEqual(config.health, .healthy) }
            else { if case .failed = config.health {} else { XCTFail() } }
        }
    }
    @MainActor
    func testAskUsesConfigurationAndPreservesMultipart() async throws {
        let transport = ServerTransport(json: #"{"answer":"Mock answer","model":"mock"}"#)
        let config = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
        try config.save("https://backend.example/")
        let frame = try makeSnapshot()
        let reply = try await ConfiguredAskService(configuration: config).ask(frame: frame, question: "Où؟")
        XCTAssertEqual(reply.answer, "Mock answer")
        let requests = await transport.requests
        XCTAssertEqual(requests.first?.url?.absoluteString, "https://backend.example/ask")
        XCTAssertNotNil(requests.first?.httpBody?.range(of: frame.jpegData))
        XCTAssertNotNil(requests.first?.httpBody?.range(of: Data("Où؟".utf8)))
    }
    @MainActor
    func testServerChangeCancelsInflightAsk() async throws {
        let transport = ServerTransport(delay: true)
        let config = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
        try config.save("https://one.example")
        let frame = try makeSnapshot()
        let task = Task { try await ConfiguredAskService(configuration: config).ask(frame: frame, question: "What?") }
        try await Task.sleep(for: .milliseconds(30))
        try config.save("https://two.example")
        do { _ = try await task.value; XCTFail() } catch { XCTAssertTrue(error is CancellationError) }
        let requests = await transport.requests
        XCTAssertEqual(requests.count, 1)
        XCTAssertEqual(requests.first?.url?.host, "one.example")
    }
    @MainActor
    func testUnconfiguredAskNeverCallsTransport() async throws {
        let transport = ServerTransport(), config = BackendConfiguration(store: MemoryBackendURLStore(), transport: ServerTransport())
        let unconfigured = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
        do { _ = try await ConfiguredAskService(configuration: unconfigured).ask(frame: makeSnapshot(), question: "What?"); XCTFail() }
        catch { XCTAssertEqual(error as? AskError, .notConfigured) }
        XCTAssertNil(config.baseURL)
        let requests = await transport.requests
        XCTAssertTrue(requests.isEmpty)
    }
    @MainActor
    func testChangingAwayAndBackRejectsUncooperativeAskAndHealth() async throws {
        for isHealth in [false, true] {
            let transport = LateTransport(isHealth: isHealth)
            let config = BackendConfiguration(store: MemoryBackendURLStore(), transport: transport)
            try config.save("https://one.example")
            let frame = try makeSnapshot()
            let ask = isHealth ? nil : Task { try await ConfiguredAskService(configuration: config).ask(frame: frame, question: "What?") }
            if isHealth { config.testConnection() }
            for _ in 0..<100 {
                if await transport.started { break }
                try await Task.sleep(for: .milliseconds(10))
            }
            let started = await transport.started
            XCTAssertTrue(started)
            try config.save("https://two.example")
            try config.save("https://one.example")
            await transport.finish()
            if let ask {
                do { _ = try await ask.value; XCTFail("Old answer accepted") }
                catch { XCTAssertTrue(error is CancellationError) }
            }
            try await Task.sleep(for: .milliseconds(30))
            XCTAssertEqual(config.health, .configured)
        }
    }

    private func makeSnapshot() throws -> CameraFrame {
        let image = CIImage(color: CIColor(red: 1, green: 0, blue: 0)).cropped(to: CGRect(x: 0, y: 0, width: 16, height: 16))
        let data = try XCTUnwrap(CIContext().jpegRepresentation(of: image, colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!, options: [:]))
        return CameraFrame(jpegData: data, receivedAt: Date(), presentationTimeSeconds: 0, width: 16, height: 16)
    }
}

// Deliberately ignores cancellation to exercise revision guards, not just URLSession cancellation.
private actor LateTransport: HTTPTransport {
    let isHealth: Bool
    var started = false
    var continuation: CheckedContinuation<Void, Never>?
    init(isHealth: Bool) { self.isHealth = isHealth }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        await withCheckedContinuation { continuation = $0; started = true }
        let json = isHealth ? #"{"status":"ok"}"# : #"{"answer":"Old server answer","model":"mock"}"#
        return (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
    }
    func finish() { continuation?.resume(); continuation = nil }
}
