import CoreImage
import Foundation
import XCTest
@testable import WorldOutLoud

private let fixedDate = Date(timeIntervalSince1970: 10_000)
private func snapshot(date: Date = fixedDate) throws -> CameraFrame {
    let image = CIImage(color: CIColor(red: 1, green: 0, blue: 0)).cropped(to: CGRect(x: 0, y: 0, width: 16, height: 24))
    let data = try XCTUnwrap(CIContext().jpegRepresentation(of: image,
        colorSpace: try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB)), options: [:]))
    return CameraFrame(jpegData: data, receivedAt: date, presentationTimeSeconds: 100, width: 16, height: 24)
}
private func changed(_ frame: CameraFrame, data: Data? = nil, width: Int? = nil, height: Int? = nil) -> CameraFrame {
    CameraFrame(jpegData: data ?? frame.jpegData, receivedAt: frame.receivedAt,
                presentationTimeSeconds: frame.presentationTimeSeconds, width: width ?? frame.width, height: height ?? frame.height)
}

private actor RecordingTransport: HTTPTransport {
    var requests: [URLRequest] = []
    let status: Int
    let body: Data
    init(status: Int = 200, body: String = #"{"answer":"Bonjour مرحبا","model":"test-model","extra":true}"#) {
        self.status = status; self.body = Data(body.utf8)
    }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        return (body, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
}

// Intercepts every request in this session. No DNS, sockets or live server.
private final class MockAskURLProtocol: URLProtocol, @unchecked Sendable {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        if request.url!.path.contains("timeout") {
            client?.urlProtocol(self, didFailWithError: URLError(.timedOut)); return
        }
        if request.url!.path.contains("offline") {
            client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet)); return
        }
        let response = HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil,
                                       headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(#"{"answer":"Test answer","model":"mock"}"#.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

private actor ControlledAskService: AskServing {
    var calls = 0
    var continuation: CheckedContinuation<AskReply, any Error>?
    func ask(frame: CameraFrame, question: String) async throws -> AskReply {
        calls += 1
        return try await withCheckedThrowingContinuation { continuation = $0 }
    }
    func finish() { continuation?.resume(returning: AskReply(answer: "Old snapshot answer", model: "mock")); continuation = nil }
}

private struct NonHTTPTransport: HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        (Data(), URLResponse(url: request.url!, mimeType: nil, expectedContentLength: 0, textEncodingName: nil))
    }
}

final class SnapshotQuestionTests: XCTestCase {
    func testNonHTTPResponseIsRejected() async throws {
        let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"), transport: NonHTTPTransport(), now: { fixedDate })
        do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
        catch { XCTAssertEqual(error as? AskError, .invalidResponse) }
    }

    func testCancelledClientDoesNotCallTransport() async throws {
        let transport = RecordingTransport()
        let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"), transport: transport, now: { fixedDate })
        let frame = try snapshot()
        let task = Task {
            withUnsafeCurrentTask { $0?.cancel() }
            return try await client.ask(frame: frame, question: "What?")
        }
        do { _ = try await task.value; XCTFail() }
        catch { XCTAssertTrue(error is CancellationError) }
        let count = await transport.requests.count
        XCTAssertEqual(count, 0)
    }

    func testMultipartRequestUsesRawJPEGAndUTF8AndExactParts() async throws {
        let transport = RecordingTransport()
        let frame = try snapshot()
        let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"), transport: transport, now: { fixedDate })
        let reply = try await client.ask(frame: frame, question: "  Où est l’entrée؟ مرحبا  ")
        XCTAssertEqual(reply, AskReply(answer: "Bonjour مرحبا", model: "test-model"))
        let requests = await transport.requests
        let request = try XCTUnwrap(requests.first)
        XCTAssertEqual(requests.count, 1)
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertEqual(request.url?.absoluteString, "https://snapshot.invalid/ask")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Accept"), "application/json")
        let contentType = try XCTUnwrap(request.value(forHTTPHeaderField: "Content-Type"))
        let boundary = try XCTUnwrap(contentType.components(separatedBy: "boundary=").last)
        let expected = AskAPIClient.multipart(jpeg: frame.jpegData, question: "Où est l’entrée؟ مرحبا", boundary: boundary)
        XCTAssertEqual(request.httpBody, expected)
        var independentlyExpected = Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"image\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8)
        independentlyExpected.append(frame.jpegData)
        independentlyExpected.append(Data("\r\n--\(boundary)\r\nContent-Disposition: form-data; name=\"question\"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nOù est l’entrée؟ مرحبا\r\n--\(boundary)--\r\n".utf8))
        XCTAssertEqual(request.httpBody, independentlyExpected)
        XCTAssertEqual(request.timeoutInterval, 300)
        let body = try XCTUnwrap(request.httpBody)
        XCTAssertNotNil(body.range(of: frame.jpegData))
        XCTAssertNotNil(body.range(of: Data("name=\"image\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8)))
        XCTAssertNotNil(body.range(of: Data("name=\"question\"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nOù est l’entrée؟ مرحبا\r\n".utf8)))
        XCTAssertTrue(body.suffix(Data("--\(boundary)--\r\n".utf8).count).elementsEqual(Data("--\(boundary)--\r\n".utf8)))
        XCTAssertNil(body.range(of: Data("receivedAt".utf8)))
    }

    func testValidationRejectsOldFutureAndInvalidDates() throws {
        for date in [fixedDate.addingTimeInterval(-5.01), fixedDate.addingTimeInterval(0.01), Date(timeIntervalSince1970: .nan)] {
            XCTAssertThrowsError(try SnapshotValidation.frame(snapshot(date: date), now: fixedDate)) { XCTAssertEqual($0 as? AskError, .staleFrame) }
        }
        XCTAssertNoThrow(try SnapshotValidation.frame(snapshot(date: fixedDate.addingTimeInterval(-5)), now: fixedDate))
    }

    func testValidationRejectsBytesPixelsCorruptionAndMetadataMismatch() throws {
        let frame = try snapshot()
        let cases: [(CameraFrame, AskError)] = [
            (changed(frame, data: Data()), .invalidImage),
            (changed(frame, data: Data(repeating: 0, count: SnapshotValidation.maxBytes + 1)), .imageSize),
            (changed(frame, width: Int.max, height: Int.max), .pixels),
            (changed(frame, width: 0), .invalidImage),
            (changed(frame, data: Data("not JPEG".utf8)), .invalidImage),
            (changed(frame, width: 17), .invalidImage)
        ]
        for (frame, expected) in cases {
            XCTAssertThrowsError(try SnapshotValidation.frame(frame, now: fixedDate)) { XCTAssertEqual($0 as? AskError, expected) }
        }
    }

    func testQuestionUsesBackendUnicodeScalarLengthAndTrims() throws {
        XCTAssertEqual(try SnapshotValidation.question(" \nBonjour مرحبا \n"), "Bonjour مرحبا")
        XCTAssertNoThrow(try SnapshotValidation.question(String(repeating: "a", count: 2000)))
        for text in [" \n", String(repeating: "a", count: 2001), String(repeating: "e\u{301}", count: 1001)] {
            XCTAssertThrowsError(try SnapshotValidation.question(text))
        }
    }

    func testValidationFailureNeverCallsTransport() async throws {
        let transport = RecordingTransport()
        let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"), transport: transport, now: { fixedDate })
        do { _ = try await client.ask(frame: snapshot(date: .distantPast), question: "What?"); XCTFail() }
        catch { XCTAssertEqual(error as? AskError, .staleFrame) }
        let count = await transport.requests.count
        XCTAssertEqual(count, 0)
    }

    func testUnconfiguredOrInsecureServerNeverCallsTransport() async throws {
        let transport = RecordingTransport()
        for url in [nil, URL(string: "http://snapshot.invalid"), URL(string: "https://user:pass@snapshot.invalid")] {
            let client = AskAPIClient(baseURL: url, transport: transport, now: { fixedDate })
            do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
            catch { XCTAssertEqual(error as? AskError, .notConfigured) }
        }
        let count = await transport.requests.count
        XCTAssertEqual(count, 0)
    }

    func testBackendStringArrayAndNonJSONErrors() async throws {
        for status in [400, 404, 413, 415, 422, 500, 502, 503, 504] {
            for body in [#"{"detail":"private server path / question / token"}"#,
                         #"{"detail":[{"msg":"private validation input","loc":["body","image"]}]}"#,
                         "<html>private proxy details</html>"] {
                let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"),
                    transport: RecordingTransport(status: status, body: body), now: { fixedDate })
                do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
                catch {
                    XCTAssertEqual(error as? AskError, .backend(status, AskAPIClient.errorMessage(status: status)))
                    XCTAssertFalse(error.localizedDescription.contains("private"))
                    XCTAssertTrue(error.localizedDescription.contains("HTTP \(status)"))
                }
            }
        }
    }

    func testMalformedEmptyOrIncompleteSuccessIsRejected() async throws {
        for body in ["not json", "{}", #"{"answer":"","model":"x"}"#, #"{"answer":"a","model":" "}"#] {
            let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"),
                transport: RecordingTransport(body: body), now: { fixedDate })
            do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
            catch { XCTAssertEqual(error as? AskError, .invalidResponse) }
        }
    }

    func testURLSessionWithMockProtocolHandlesSuccessTimeoutAndOffline() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [MockAskURLProtocol.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let transport = URLSessionTransport(session: session)
        for path in ["success", "timeout", "offline"] {
            let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid/\(path)"), transport: transport, now: { fixedDate })
            do {
                let reply = try await client.ask(frame: snapshot(), question: "What?")
                XCTAssertEqual(path, "success")
                XCTAssertEqual(reply.answer, "Test answer")
            } catch {
                XCTAssertEqual(error as? AskError, path == "timeout" ? .timeout : .network)
            }
        }
    }

    func testAskDisconnectDNSTLSAndCancellation() async throws {
        for (code, expected) in [(URLError.Code.networkConnectionLost, AskError.network),
                                 (.cannotFindHost, .dns), (.dnsLookupFailed, .dns),
                                 (.secureConnectionFailed, .tls), (.serverCertificateUntrusted, .tls),
                                 (.serverCertificateHasBadDate, .tls), (.timedOut, .timeout)] {
            let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"),
                transport: FailingTransport(code: code), now: { fixedDate })
            do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
            catch { XCTAssertEqual(error as? AskError, expected) }
        }
        let client = AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"),
            transport: FailingTransport(code: .cancelled), now: { fixedDate })
        do { _ = try await client.ask(frame: snapshot(), question: "What?"); XCTFail() }
        catch { XCTAssertTrue(error is CancellationError) }
    }

    @MainActor
    func testModelRequiresActionAndRejectsMissingFrame() async throws {
        let service = ControlledAskService()
        let controlled = SnapshotQuestionModel(client: service)
        controlled.question = "What?"
        try await Task.sleep(for: .milliseconds(20))
        let count = await service.calls
        XCTAssertEqual(count, 0)
        controlled.submit(frame: nil)
        XCTAssertNotNil(controlled.errorMessage)
        XCTAssertFalse(controlled.isLoading)
        XCTAssertNil(controlled.reply)
    }

    @MainActor
    func testModelLoadingDeduplicationSuccessAndEditClearsAnswer() async throws {
        let service = ControlledAskService(), model = SnapshotQuestionModel(client: service)
        model.question = "What?"
        model.submit(frame: try snapshot())
        model.submit(frame: try snapshot())
        XCTAssertTrue(model.isLoading)
        try await Task.sleep(for: .milliseconds(30))
        let count = await service.calls
        XCTAssertEqual(count, 1)
        await service.finish()
        try await Task.sleep(for: .milliseconds(30))
        XCTAssertEqual(model.reply?.model, "mock")
        XCTAssertFalse(model.isLoading)
        model.question = "A different question"
        XCTAssertNil(model.reply)
    }

    @MainActor
    func testModelCancelRejectsLateAnswerEvenWhenServiceIgnoresCancellation() async throws {
        let service = ControlledAskService(), model = SnapshotQuestionModel(client: service)
        model.question = "What?"
        model.submit(frame: try snapshot())
        try await Task.sleep(for: .milliseconds(30))
        model.cancel()
        await service.finish()
        try await Task.sleep(for: .milliseconds(30))
        XCTAssertFalse(model.isLoading)
        XCTAssertNil(model.reply)
        XCTAssertNil(model.errorMessage)
    }

    @MainActor
    func testEditingQuestionRejectsPendingAnswer() async throws {
        let service = ControlledAskService(), model = SnapshotQuestionModel(client: service)
        model.question = "First question"
        model.submit(frame: try snapshot())
        try await Task.sleep(for: .milliseconds(30))
        model.question = "New question"
        await service.finish()
        try await Task.sleep(for: .milliseconds(30))
        XCTAssertNil(model.reply)
        XCTAssertFalse(model.isLoading)
    }

    @MainActor
    func testModelBackendFailureAndDeliberateRetry() async throws {
        let transport = RecordingTransport(status: 503, body: #"{"detail":"Unavailable"}"#)
        let model = SnapshotQuestionModel(client: AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"),
            transport: transport, now: { fixedDate }))
        model.question = "What?"
        for _ in 0..<2 {
            model.submit(frame: try snapshot())
            for _ in 0..<50 where model.isLoading { try await Task.sleep(for: .milliseconds(10)) }
            XCTAssertFalse(model.isLoading)
            XCTAssertEqual(model.errorMessage, AskError.backend(503, AskAPIClient.errorMessage(status: 503)).localizedDescription)
            XCTAssertNil(model.reply)
        }
        let count = await transport.requests.count
        XCTAssertEqual(count, 2)
    }
}

private struct FailingTransport: HTTPTransport {
    let code: URLError.Code
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) { throw URLError(code) }
}
