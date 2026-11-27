@preconcurrency import AVFoundation
import CoreImage
import XCTest
@testable import WorldOutLoud

private let assistantJSON = #"{"question":"Où est la porte؟","language":null,"answer":"Test answer.","speech_model":"test-speech","vision_model":"test-vision","transcription_seconds":0.1,"retrieval_seconds":0.0,"answering_seconds":0.2,"total_seconds":0.3,"extra":true}"#

private actor AssistantTransport: HTTPTransport {
    var requests: [URLRequest] = []
    let statuses: [Int]
    let json: String
    let failure: URLError.Code?
    init(statuses: [Int] = [200], json: String = assistantJSON, failure: URLError.Code? = nil) {
        self.statuses = statuses; self.json = json; self.failure = failure
    }
    func send(_ request: URLRequest) throws -> (Data, URLResponse) {
        requests.append(request)
        if let failure { throw URLError(failure) }
        let status = statuses[min(requests.count - 1, statuses.count - 1)]
        return (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
}
private actor HeldAssistant: AssistantServing {
    var calls = 0
    var continuation: CheckedContinuation<AssistantReply, Never>?
    func ask(_ draft: CameraVoiceQuestion) async -> AssistantReply {
        calls += 1
        return await withCheckedContinuation { continuation = $0 }
    }
    func finish() throws {
        continuation?.resume(returning: try JSONDecoder().decode(AssistantReply.self, from: Data(assistantJSON.utf8)))
        continuation = nil
    }
}
private final class AssistantURLProtocol: URLProtocol, @unchecked Sendable {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(assistantJSON.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}
private struct NonHTTPAssistant: HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        (Data(), URLResponse(url: request.url!, mimeType: nil, expectedContentLength: 0, textEncodingName: nil))
    }
}
private final class DraftClock: @unchecked Sendable {
    private let lock = NSLock()
    private var calls = 0
    let date: Date
    init(date: Date) { self.date = date }
    func now() -> Date { lock.withLock { calls += 1; return date.addingTimeInterval(calls == 1 ? 0 : 121) } }
}
private struct FailingAssistant: AssistantServing {
    let backend: Bool
    func ask(_ draft: CameraVoiceQuestion) async throws -> AssistantReply {
        if backend { throw AskError.backend(500, "private transcript/path") }
        throw NSError(domain: "private details", code: 1)
    }
}
private final class CancelPreparationClock: @unchecked Sendable {
    private let lock = NSLock()
    private var calls = 0
    let date: Date
    init(_ date: Date) { self.date = date }
    func now() -> Date {
        let count = lock.withLock { calls += 1; return calls }
        if count == 2 { withUnsafeCurrentTask { $0?.cancel() } }
        return date
    }
}
@MainActor
private struct GrantedAssistantAccess: MicrophoneAccess {
    var permission: MicrophonePermission { .granted }
    func request() async -> Bool { true }
}
private actor FixtureAudio: AudioRecording {
    let audio: VoiceRecording
    var starts = 0
    init(_ audio: VoiceRecording) { self.audio = audio }
    func start(events: @escaping @Sendable (RecordingEvent) -> Void) { starts += 1 }
    func progress() -> RecordingProgress { RecordingProgress(duration: audio.duration, sizeBytes: audio.sizeBytes) }
    func stop() -> VoiceRecording { audio }
    func cancel() throws { if FileManager.default.fileExists(atPath: audio.fileURL.path) { try FileManager.default.removeItem(at: audio.fileURL) } }
}

@MainActor
final class AssistantQuestionTests: XCTestCase {
    func testOptionalSessionProvenanceDecodesWithoutBreakingLegacyReplies() throws {
        let legacy = try JSONDecoder().decode(AssistantReply.self, from: Data(assistantJSON.utf8))
        XCTAssertNil(legacy.evidence_mode)
        let payload = assistantJSON.replacingOccurrences(of: #""extra":true"#,
            with: #""evidence_mode":"historical","evidence_source":"stored","frame_id":42,"sampled_at":"2026-11-14T10:00:00Z""#)
        let scoped = try JSONDecoder().decode(AssistantReply.self, from: Data(payload.utf8))
        XCTAssertEqual(scoped.evidence_mode, "historical")
        XCTAssertEqual(scoped.frame_id, 42)
    }

    func testMemoryModeIsExplicitAndLegacyMultipartStaysCompatible() {
        let enabled = AssistantAPIClient.multipart(audio: Data([1]), jpeg: Data(), boundary: "test", includeImage: false, automaticMemory: true)
        XCTAssertTrue(String(decoding: enabled, as: UTF8.self).contains("name=\"mode\"\r\n\r\nauto"))
        let legacy = AssistantAPIClient.multipart(audio: Data([1]), jpeg: Data(), boundary: "test", includeImage: false)
        XCTAssertFalse(String(decoding: legacy, as: UTF8.self).contains("name=\"mode\""))
    }
    private func fixture(age: TimeInterval = 0, seconds: Double = 0.25) throws -> CameraVoiceQuestion {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("assistant-fixture-\(UUID()).m4a")
        do {
            do {
                let file = try AVAudioFile(forWriting: url, settings: AudioRecordingLimits.settings)
                let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(seconds * 16000)))
                buffer.frameLength = buffer.frameCapacity
                let samples = try XCTUnwrap(buffer.floatChannelData)[0]
                for i in 0..<Int(buffer.frameLength) { samples[i] = 0 }
                try file.write(from: buffer)
            }
            let audio = try AudioRecordingLimits.validate(url)
            let image = CIImage(color: CIColor(red: 1, green: 0, blue: 0)).cropped(to: CGRect(x: 0, y: 0, width: 16, height: 24))
            let data = try XCTUnwrap(CIContext().jpegRepresentation(of: image,
                colorSpace: try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB)), options: [:]))
            return CameraVoiceQuestion(snapshot: CameraFrame(jpegData: data, receivedAt: Date().addingTimeInterval(-age), presentationTimeSeconds: 0, width: 16, height: 24), audio: audio)
        } catch { try? FileManager.default.removeItem(at: url); throw error }
    }
    private func remove(_ draft: CameraVoiceQuestion) { try? FileManager.default.removeItem(at: draft.audio.fileURL) }
    private func client(_ transport: any HTTPTransport, now: @escaping @Sendable () -> Date = { Date() }) -> AssistantAPIClient {
        AssistantAPIClient(baseURL: URL(string: "https://backend.example"), transport: transport, now: now)
    }
    private func wait(_ model: AssistantQuestionModel) async throws {
        for _ in 0..<100 where model.isLoading { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertFalse(model.isLoading)
    }
    private func started(_ service: HeldAssistant) async throws {
        for _ in 0..<100 {
            if await service.calls > 0 { return }
            try await Task.sleep(for: .milliseconds(10))
        }
        XCTFail("Request did not start")
    }

    func testAnswerSpeechRequiresExplicitActionAndStopsWithLifecycle() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let driver = SpeechSpy()
        let speech = AnswerSpeechService(driver: driver)
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        let model = AssistantQuestionModel(speech: speech)
        model.use(service: client(AssistantTransport()), configuration: configuration)
        model.send(draft); try await wait(model)
        XCTAssertNotNil(model.reply)
        XCTAssertEqual(driver.texts, [])
        model.speakAnswer()
        XCTAssertEqual(driver.texts, ["Test answer."])
        XCTAssertTrue(speech.isSpeaking)
        model.dismissAnswer()
        XCTAssertFalse(speech.isSpeaking)
        model.speakAnswer()
        XCTAssertEqual(driver.texts.count, 1)
        model.send(draft); try await wait(model)
        model.speakAnswer()
        model.speechLanguage = .arabic
        XCTAssertFalse(speech.isSpeaking)
        model.speakAnswer()
        XCTAssertEqual(driver.languages.last, .arabic)
        configuration.clear()
        XCTAssertNil(model.reply)
        XCTAssertFalse(speech.isSpeaking)
        model.send(draft); try await wait(model)
        model.speakAnswer()
        model.reset() // Called synchronously before Record, navigation and inactivity.
        XCTAssertFalse(speech.isSpeaking)
        XCTAssertNil(model.reply)
    }

    func testExactMultipartPairAndActualResponseSchema() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        let reply = try await client(transport).ask(draft)
        XCTAssertEqual(reply.question, "Où est la porte؟"); XCTAssertNil(reply.language)
        XCTAssertEqual(reply.speech_model, "test-speech"); XCTAssertEqual(reply.vision_model, "test-vision")
        XCTAssertEqual(reply.total_seconds, 0.3)
        let requests = await transport.requests
        let request = try XCTUnwrap(requests.first)
        XCTAssertEqual(requests.count, 1)
        XCTAssertEqual(request.url?.absoluteString, "https://backend.example/assistant/ask")
        XCTAssertEqual(request.httpMethod, "POST"); XCTAssertEqual(request.timeoutInterval, 300)
        XCTAssertEqual(request.value(forHTTPHeaderField: "Accept"), "application/json")
        let contentType = try XCTUnwrap(request.value(forHTTPHeaderField: "Content-Type"))
        XCTAssertTrue(contentType.hasPrefix("multipart/form-data; boundary=WorldOutLoud-"))
        let boundary = contentType.components(separatedBy: "boundary=")[1]
        var expected = Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"question.m4a\"\r\nContent-Type: audio/mp4\r\n\r\n".utf8)
        expected.append(try Data(contentsOf: draft.audio.fileURL))
        expected.append(Data("\r\n--\(boundary)\r\nContent-Disposition: form-data; name=\"image\"; filename=\"snapshot.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8))
        expected.append(draft.snapshot.jpegData)
        expected.append(Data("\r\n--\(boundary)--\r\n".utf8))
        XCTAssertEqual(request.httpBody, expected)
        XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
    }
    func testURLSessionIsInterceptedWithoutNetwork() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let config = URLSessionConfiguration.ephemeral; config.protocolClasses = [AssistantURLProtocol.self]
        let session = URLSession(configuration: config); defer { session.invalidateAndCancel() }
        let reply = try await client(URLSessionTransport(session: session)).ask(draft)
        XCTAssertEqual(reply.answer, "Test answer.")
    }
    func testInvalidEmptyAndIncompleteResponsesAreRejected() async throws {
        let draft = try fixture(); defer { remove(draft) }
        for json in ["not JSON", "{}", assistantJSON.replacingOccurrences(of: "Test answer.", with: "  "), assistantJSON.replacingOccurrences(of: "Où est la porte؟", with: ""), assistantJSON.replacingOccurrences(of: "\"total_seconds\":0.3", with: "\"total_seconds\":-1"), assistantJSON.replacingOccurrences(of: "\"language\":null", with: "\"language\":42")] {
            do { _ = try await client(AssistantTransport(json: json)).ask(draft); XCTFail() }
            catch { XCTAssertEqual(error as? AssistantAskError, .invalidResponse) }
        }
    }
    func testHTTPFailuresNeverExposeDetailOrProxyBodies() async throws {
        let draft = try fixture(); defer { remove(draft) }
        for status in [400, 401, 403, 404, 413, 415, 422, 500, 502, 503, 504] {
            for body in [#"{"detail":"private transcript/path"}"#, #"{"detail":[{"msg":"private input"}]}"#, "<html>private proxy</html>"] {
                do { _ = try await client(AssistantTransport(statuses: [status], json: body)).ask(draft); XCTFail() }
                catch { XCTAssertEqual(error as? AssistantAskError, .backend(status)); XCTAssertFalse(error.localizedDescription.contains("private")) }
            }
        }
    }
    func testNetworkTimeoutDNSTLSAndDisconnectErrors() async throws {
        let draft = try fixture(); defer { remove(draft) }
        for (code, expected) in [(URLError.Code.timedOut, AskError.timeout), (.notConnectedToInternet, .network), (.networkConnectionLost, .network), (.cannotFindHost, .dns), (.dnsLookupFailed, .dns), (.secureConnectionFailed, .tls), (.serverCertificateUntrusted, .tls)] {
            do { _ = try await client(AssistantTransport(failure: code)).ask(draft); XCTFail() }
            catch { XCTAssertEqual(error as? AskError, expected) }
        }
        do { _ = try await client(AssistantTransport(failure: .cancelled)).ask(draft); XCTFail() }
        catch { XCTAssertTrue(error is CancellationError) }
    }
    func testMissingOrInvalidOriginNeverUploads() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        for url in [nil, URL(string: "http://backend.example"), URL(string: "https://user:secret@backend.example"), URL(string: "https://backend.example/api")] {
            do { _ = try await AssistantAPIClient(baseURL: url, transport: transport).ask(draft); XCTFail() }
            catch { XCTAssertEqual(error as? AssistantAskError, .notConfigured) }
        }
        let requests = await transport.requests; XCTAssertTrue(requests.isEmpty)
    }
    func testSnapshotAgeAllowsRecordingTimeButExpiresAfterTwoMinutes() async throws {
        let draft = try fixture(age: 60); defer { remove(draft) }
        let transport = AssistantTransport()
        let date = draft.snapshot.receivedAt
        _ = try await client(transport, now: { date.addingTimeInterval(120) }).ask(draft)
        for offset in [120.01, -0.01, .nan] {
            do { _ = try await client(transport, now: { date.addingTimeInterval(offset) }).ask(draft); XCTFail() }
            catch { XCTAssertEqual(error as? AssistantAskError, .expiredSnapshot) }
        }
        let count = await transport.requests.count; XCTAssertEqual(count, 1)
    }
    func testExpirationDuringPreparationPreventsTransport() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let clock = DraftClock(date: draft.snapshot.receivedAt), transport = AssistantTransport()
        do { _ = try await client(transport, now: { clock.now() }).ask(draft); XCTFail() }
        catch { XCTAssertEqual(error as? AssistantAskError, .expiredSnapshot) }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testInvalidAndOversizeImageNeverUploads() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        for (bytes, width, expected) in [(Data("not JPEG".utf8), 16, AskError.invalidImage), (draft.snapshot.jpegData, 17, .invalidImage), (Data(repeating: 0, count: SnapshotValidation.maxBytes + 1), 16, .imageSize)] {
            let frame = CameraFrame(jpegData: bytes, receivedAt: Date(), presentationTimeSeconds: 0, width: width, height: 24)
            do { _ = try await client(transport).ask(CameraVoiceQuestion(snapshot: frame, audio: draft.audio)); XCTFail() }
            catch { XCTAssertEqual(error as? AskError, expected) }
        }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testMissingCorruptEmptyAudioAndMetadataMismatchNeverUpload() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        let wrong = VoiceRecording(fileURL: draft.audio.fileURL, duration: draft.audio.duration + 1, sizeBytes: draft.audio.sizeBytes, mimeType: "audio/mp4")
        do { _ = try await client(transport).ask(CameraVoiceQuestion(snapshot: draft.snapshot, audio: wrong)); XCTFail() }
        catch { XCTAssertEqual(error as? AssistantAskError, .invalidAudio) }
        for bytes in [Data(), Data("invalid M4A".utf8)] {
            try bytes.write(to: draft.audio.fileURL)
            do { _ = try await client(transport).ask(draft); XCTFail() } catch { XCTAssertTrue(error is VoiceError) }
        }
        try FileManager.default.removeItem(at: draft.audio.fileURL)
        do { _ = try await client(transport).ask(draft); XCTFail() } catch { XCTAssertTrue(error is VoiceError) }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testOversizeAudioNeverUploads() async throws {
        let draft = try fixture(); defer { remove(draft) }
        try Data(repeating: 0, count: AudioRecordingLimits.maxBytes + 1).write(to: draft.audio.fileURL)
        let transport = AssistantTransport()
        do { _ = try await client(transport).ask(draft); XCTFail() }
        catch { XCTAssertEqual(error as? VoiceError, .size) }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testNonHTTPResponseIsRejected() async throws {
        let draft = try fixture(); defer { remove(draft) }
        do { _ = try await client(NonHTTPAssistant()).ask(draft); XCTFail() }
        catch { XCTAssertEqual(error as? AssistantAskError, .invalidResponse) }
    }
    func testPreCancelledRequestDoesNotReadOrUpload() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        let api = client(transport)
        let task = Task { withUnsafeCurrentTask { $0?.cancel() }; return try await api.ask(draft) }
        do { _ = try await task.value; XCTFail() } catch { XCTAssertTrue(error is CancellationError) }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testCancellationAtPreparationReturnNeverCallsTransport() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport(), clock = CancelPreparationClock(draft.snapshot.receivedAt)
        let api = client(transport, now: { clock.now() })
        let task = Task { try await api.ask(draft) }
        do { _ = try await task.value; XCTFail() } catch { XCTAssertTrue(error is CancellationError) }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testNoSubmissionOnCreationAndMissingMediaOrService() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let service = HeldAssistant()
        let model = AssistantQuestionModel(service: service)
        model.send(nil); XCTAssertEqual(model.errorMessage, AssistantAskError.missingMedia.localizedDescription)
        let missing = AssistantQuestionModel(); missing.send(draft)
        XCTAssertEqual(missing.errorMessage, AssistantAskError.notConfigured.localizedDescription)
        let count = await service.calls; XCTAssertEqual(count, 0)
    }
    func testLoadingDuplicateSuppressionSuccessAndDismissAnswer() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let service = HeldAssistant(), model = AssistantQuestionModel()
        model.use(service: service); model.send(draft); model.send(draft)
        XCTAssertTrue(model.isLoading); try await started(service)
        let count = await service.calls; XCTAssertEqual(count, 1)
        try await service.finish(); try await wait(model)
        XCTAssertEqual(model.reply?.answer, "Test answer.")
        model.dismissAnswer(); XCTAssertNil(model.reply)
    }
    func testCancellationRejectsUncooperativeLateAnswerAndKeepsMedia() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let service = HeldAssistant(), model = AssistantQuestionModel()
        model.use(service: service); model.send(draft); try await started(service)
        model.cancelRequest(); try await service.finish()
        try await Task.sleep(for: .milliseconds(20))
        XCTAssertFalse(model.isLoading); XCTAssertNil(model.reply)
        XCTAssertTrue(FileManager.default.fileExists(atPath: draft.audio.fileURL.path))
    }
    func testServerChangeAwayAndBackRejectsLateResponse() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        try configuration.save("https://one.example")
        let held = HeldAssistant()
        let service = ConfiguredAssistantService(configuration: configuration, clientOverride: held)
        let task = Task { try await service.ask(draft) }; try await started(held)
        try configuration.save("https://two.example"); try configuration.save("https://one.example")
        try await held.finish()
        do { _ = try await task.value; XCTFail() } catch { XCTAssertTrue(error is CancellationError) }
    }
    func testConfigurationChangeSynchronouslyInvalidatesSubmissionModel() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        try configuration.save("https://backend.example")
        let held = HeldAssistant(), model = AssistantQuestionModel()
        model.use(service: ConfiguredAssistantService(configuration: configuration, clientOverride: held), configuration: configuration)
        model.send(draft); try await started(held)
        XCTAssertTrue(model.isLoading)
        try configuration.save("https://other.example")
        XCTAssertFalse(model.isLoading)
        XCTAssertNil(model.reply)
        try await held.finish(); try await Task.sleep(for: .milliseconds(20))
        XCTAssertNil(model.reply)
        XCTAssertTrue(FileManager.default.fileExists(atPath: draft.audio.fileURL.path))
    }
    func testUnconfiguredAdapterDoesNotCallService() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let held = HeldAssistant(), configuration = BackendConfiguration(store: MemoryBackendURLStore())
        do { _ = try await ConfiguredAssistantService(configuration: configuration, clientOverride: held).ask(draft); XCTFail() }
        catch { XCTAssertEqual(error as? AssistantAskError, .notConfigured) }
        let count = await held.calls; XCTAssertEqual(count, 0)
    }
    func testFailureRetryUsesSameDraftAndCleanupDeletesAudio() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let recorder = FixtureAudio(draft.audio)
        let voice = VoiceRecordingModel(access: GrantedAssistantAccess(), driver: recorder, automaticallyMonitor: false, snapshotProvider: { draft.snapshot })
        voice.record()
        for _ in 0..<100 where voice.state != .recording { try await Task.sleep(for: .milliseconds(10)) }
        voice.stop()
        for _ in 0..<100 where voice.state != .stopped { try await Task.sleep(for: .milliseconds(10)) }
        let transport = AssistantTransport(statuses: [503, 200]), model = AssistantQuestionModel()
        model.use(service: client(transport))
        model.send(voice.cameraQuestion); try await wait(model)
        XCTAssertNotNil(model.errorMessage); XCTAssertTrue(FileManager.default.fileExists(atPath: draft.audio.fileURL.path))
        model.send(voice.cameraQuestion); try await wait(model)
        XCTAssertEqual(model.reply?.answer, "Test answer.")
        let requests = await transport.requests, starts = await recorder.starts
        XCTAssertEqual(requests.count, 2); XCTAssertEqual(starts, 1)
        for request in requests { XCTAssertNotNil(request.httpBody?.range(of: draft.snapshot.jpegData)) }
        model.reset(); voice.leave()
        for _ in 0..<100 where voice.state == .cleaning { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: draft.audio.fileURL.path)); XCTAssertNil(voice.snapshot)
    }
    func testClearAndParentCancellationRejectPendingConfiguredReplies() async throws {
        let draft = try fixture(); defer { remove(draft) }
        for clear in [false, true] {
            let configuration = BackendConfiguration(store: MemoryBackendURLStore())
            try configuration.save("https://backend.example")
            let held = HeldAssistant()
            let service = ConfiguredAssistantService(configuration: configuration, clientOverride: held)
            let task = Task { try await service.ask(draft) }; try await started(held)
            if clear { configuration.clear() } else { task.cancel() }
            try await held.finish()
            do { _ = try await task.value; XCTFail() } catch { XCTAssertTrue(error is CancellationError) }
        }
    }
    func testUnknownAndLegacyBackendErrorTextIsSanitized() async throws {
        let draft = try fixture(); defer { remove(draft) }
        for backend in [false, true] {
            let model = AssistantQuestionModel(service: FailingAssistant(backend: backend))
            model.send(draft); try await wait(model)
            let message = try XCTUnwrap(model.errorMessage)
            XCTAssertFalse(message.contains("private"))
        }
    }
    func testWrongMIMEAndSizeMetadataNeverUpload() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let transport = AssistantTransport()
        for (mime, size) in [("audio/wav", draft.audio.sizeBytes), ("audio/mp4", draft.audio.sizeBytes + 1)] {
            let audio = VoiceRecording(fileURL: draft.audio.fileURL, duration: draft.audio.duration, sizeBytes: size, mimeType: mime)
            do { _ = try await client(transport).ask(CameraVoiceQuestion(snapshot: draft.snapshot, audio: audio)); XCTFail() }
            catch { XCTAssertEqual(error as? AssistantAskError, .invalidAudio) }
        }
        let count = await transport.requests.count; XCTAssertEqual(count, 0)
    }
    func testDeleteDuringRequestRejectsLateAnswerAndReleasesBothMedia() async throws {
        let draft = try fixture(); defer { remove(draft) }
        let recorder = FixtureAudio(draft.audio)
        let voice = VoiceRecordingModel(access: GrantedAssistantAccess(), driver: recorder, automaticallyMonitor: false, snapshotProvider: { draft.snapshot })
        voice.record()
        for _ in 0..<100 where voice.state != .recording { try await Task.sleep(for: .milliseconds(10)) }
        voice.stop()
        for _ in 0..<100 where voice.state != .stopped { try await Task.sleep(for: .milliseconds(10)) }
        let held = HeldAssistant(), model = AssistantQuestionModel()
        model.use(service: held); model.send(voice.cameraQuestion); try await started(held)
        model.reset(); voice.cancel(); try await held.finish()
        for _ in 0..<100 where voice.state == .cleaning { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertNil(model.reply); XCTAssertNil(voice.cameraQuestion)
        XCTAssertFalse(FileManager.default.fileExists(atPath: draft.audio.fileURL.path))
    }
}

@MainActor
private final class SpeechSpy: AnswerSpeechDriving {
    var texts: [String] = []
    var languages: [AnswerLanguage] = []
    var callbacks: [@MainActor (SpeechEvent) -> Void] = []
    var failure: AnswerSpeechError?
    var active = false
    /// Utterances replaced by a new speak() (the driver replaces its own utterance without releasing the session).
    var replaced = 0
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws {
        if let failure { throw failure }
        if active { replaced += 1 }
        texts.append(text); languages.append(language); callbacks.append(completion); active = true
    }
    func stop() { active = false }
}

@MainActor
final class AnswerSpeechTests: XCTestCase {
    func testDiagnosticArgumentsRequireExplicitSupportedLanguage() {
        for arguments in [[], ["--tts-diagnostics"], ["--tts-diagnostics", "de"], ["--tts-diagnostics", ""]] {
            XCTAssertNil(AssistantTestScenario.speechDiagnostic(arguments: arguments))
        }
        for language in AnswerLanguage.allCases {
            let reply = AssistantTestScenario.speechDiagnostic(arguments: ["--tts-diagnostics", language.rawValue])
            XCTAssertEqual(reply?.language, language.rawValue)
            XCTAssertTrue(reply?.isValid == true)
            XCTAssertEqual(reply?.vision_model, "offline-fixture")
        }
    }
    func testDiagnosticAnswerStaysSilentAndReplacesSpeechWithoutOverlap() throws {
        let driver = SpeechSpy()
        let speech = AnswerSpeechService(driver: driver)
        let model = AssistantQuestionModel(speech: speech)
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        for language in AnswerLanguage.allCases {
            let reply = try XCTUnwrap(AssistantTestScenario.speechDiagnostic(arguments: ["--tts-diagnostics", language.rawValue]))
            model.presentDiagnostic(reply, configuration: configuration)
            XCTAssertFalse(speech.isSpeaking)
            XCTAssertEqual(model.speechLanguage, language)
            model.speakAnswer()
            XCTAssertEqual(driver.languages.last, language)
            model.speakAnswer()
            XCTAssertTrue(speech.isSpeaking)
        }
        XCTAssertEqual(driver.texts.count, 6)
        model.reset()
        XCTAssertFalse(driver.active)
        XCTAssertNil(model.reply)
    }
    func testDiagnosticServerRevisionInvalidatesAnswerAndSpeech() throws {
        let driver = SpeechSpy()
        let model = AssistantQuestionModel(speech: AnswerSpeechService(driver: driver))
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        let reply = try XCTUnwrap(AssistantTestScenario.speechDiagnostic(arguments: ["--tts-diagnostics", "ar"]))
        model.presentDiagnostic(reply, configuration: configuration)
        model.speakAnswer()
        _ = try configuration.save("https://example.invalid")
        XCTAssertFalse(driver.active)
        XCTAssertNil(model.reply)
    }
    func testLanguageTagsAndUnavailableLanguages() {
        for (tag, expected) in [("en-US", AnswerLanguage.english), ("FR_fr", .french), ("ar-LB", .arabic)] {
            XCTAssertEqual(AnswerLanguage.detected(tag), expected)
        }
        XCTAssertNil(AnswerLanguage.detected(nil))
        XCTAssertNil(AnswerLanguage.detected("de"))
    }
    func testReplayStopsPreviousAndIgnoresLateCompletion() {
        let driver = SpeechSpy(), service: AnswerSpeechService
        service = AnswerSpeechService(driver: driver)
        service.speak("First", language: .french)
        service.speak("First", language: .french)
        XCTAssertEqual(driver.texts, ["First", "First"])
        XCTAssertEqual(driver.replaced, 1)   // replaced in place: no session teardown between the two
        driver.callbacks[0](.finished)
        XCTAssertTrue(service.isSpeaking)
        driver.callbacks[1](.finished)
        XCTAssertFalse(service.isSpeaking)
        XCTAssertEqual(service.message, "Finished speaking.")
    }
    func testInterruptionNeverAutomaticallyResumes() {
        let driver = SpeechSpy(), service: AnswerSpeechService
        service = AnswerSpeechService(driver: driver)
        service.speak("مرحبا", language: .arabic)
        driver.callbacks[0](.interrupted)
        XCTAssertFalse(service.isSpeaking)
        XCTAssertTrue(service.message.contains("interrupted"))
        XCTAssertEqual(driver.texts.count, 1)
        service.stop()
        driver.callbacks[0](.finished)
        XCTAssertEqual(service.message, "Ready to speak.")
    }
    func testUnavailableVoiceAndRecordingConflictAreActionable() {
        for failure in [AnswerSpeechError.unavailable, .busy, .session] {
            let driver = SpeechSpy()
            driver.failure = failure
            let service = AnswerSpeechService(driver: driver)
            service.speak("Bonjour", language: .french)
            XCTAssertFalse(service.isSpeaking)
            XCTAssertFalse(driver.active)
            XCTAssertNotEqual(service.message, "Ready to speak.")
        }
    }
    func testEmptyAnswerDoesNotStartSpeech() {
        let driver = SpeechSpy(), service: AnswerSpeechService
        service = AnswerSpeechService(driver: driver)
        service.speak(" \n", language: .english)
        XCTAssertEqual(driver.texts.count, 0)
    }
    func testLingeringSpeechSessionYieldsAtOnceToTheMicrophoneOrATone() {
        let lease = AudioSessionLease(), speech = UUID(), recorder = UUID()
        XCTAssertTrue(lease.acquire(speech))
        XCTAssertFalse(lease.acquire(recorder))           // while speaking: exclusive
        lease.linger(speech)                              // between two sentences
        XCTAssertTrue(lease.owns(speech))
        XCTAssertTrue(lease.acquire(speech))              // the next sentence reuses the session...
        lease.linger(speech)
        XCTAssertTrue(lease.acquire(recorder))            // ...or the microphone takes it over immediately
        XCTAssertFalse(lease.owns(speech))
        XCTAssertFalse(lease.acquire(speech))
        lease.release(speech)                             // a late release by the old owner changes nothing
        XCTAssertTrue(lease.owns(recorder))
        lease.release(recorder)
    }
    func testAutomaticVoiceIsTheMostNaturalInstalledOne() {
        func rank(_ id: String, _ language: String, _ quality: Int, novelty: Bool = false, for target: AnswerLanguage = .english,
                  regions: [String] = ["en-US"]) -> Int? {
            AnswerSpeechService.rank(identifier: id, language: language, quality: quality, novelty: novelty, personal: false,
                                     for: target, preferredRegions: regions)
        }
        let premium = rank("com.apple.voice.premium.en-US.Zoe", "en-US", 3)!
        let enhanced = rank("com.apple.voice.enhanced.en-US.Evan", "en-US", 2)!
        let compact = rank("com.apple.voice.compact.en-US.Samantha", "en-US", 1)!
        XCTAssertGreaterThan(premium, enhanced); XCTAssertGreaterThan(enhanced, compact)
        XCTAssertNil(rank("com.apple.eloquence.en-US.Eddy", "en-US", 1))            // formant voice: robotic
        XCTAssertNil(rank("com.apple.speech.synthesis.voice.Zarvox", "en-US", 1, novelty: true))
        XCTAssertNil(rank("com.apple.voice.compact.fr-FR.Thomas", "fr-FR", 1))      // wrong language
        // Same quality: the user's own region first (an en-GB user hears a British voice).
        XCTAssertGreaterThan(rank("gb", "en-GB", 2, regions: ["en-GB"])!, rank("us", "en-US", 2, regions: ["en-GB"])!)
        XCTAssertNotNil(rank("com.apple.voice.compact.ar-001.Maged", "ar-001", 1, for: .arabic, regions: []))
        XCTAssertGreaterThan(rank("ar", "ar-001", 2, for: .arabic, regions: [])!, rank("ar", "ar-001", 1, for: .arabic, regions: [])!)
    }
    func testAudioSessionLeaseExcludesSpeechAndRecordingOwners() {
        let lease = AudioSessionLease(), recorder = UUID(), speech = UUID()
        XCTAssertTrue(lease.acquire(recorder))
        XCTAssertFalse(lease.acquire(speech))
        lease.release(speech)
        XCTAssertFalse(lease.acquire(speech))
        lease.release(recorder)
        XCTAssertTrue(lease.acquire(speech))
        XCTAssertFalse(lease.acquire(recorder))
        lease.release(speech)
    }
}
