@preconcurrency import AVFoundation
import XCTest
@testable import WorldOutLoud

private actor HTTPSStreamFixture: HTTPTransport {
    private(set) var requests: [URLRequest] = []
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        let json = request.httpMethod == "POST"
            ? #"{"sequence":7,"acknowledgment":"processed","stored":false}"#
            : #"{"protocol":"1.0"}"#
        return (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
    }
}

@MainActor
final class HTTPSStreamingContractTests: XCTestCase {
    func testNegotiationMultipartAndMatchingProcessingReceipt() async throws {
        let origin = URL(string: "https://backend.example")!
        let sid = UUID().uuidString.lowercased(), token = String(repeating: "t", count: 43)
        let fixture = HTTPSStreamFixture()
        let sender = HTTPSFrameStreamingTransport(credentials: StreamingCredentials(origin: origin, sessionID: sid, token: token), transport: fixture)
        try await sender.connect()
        let frame = CameraFrame(jpegData: Data([0xff,0xd8,0xff,0xd9]), receivedAt: Date(timeIntervalSince1970: 1000), presentationTimeSeconds: 1, width: 16, height: 16)
        try await sender.send(StreamingFrame(sequence: 7, capturedUptime: 1, image: frame))
        await sender.disconnect()
        let requests = await fixture.requests
        XCTAssertEqual(requests.count, 2)
        XCTAssertEqual(requests[1].url?.path, "/sessions/\(sid)/frames")
        XCTAssertEqual(requests[1].value(forHTTPHeaderField: "Authorization"), "Bearer \(token)")
        let body = String(decoding: try XCTUnwrap(requests[1].httpBody), as: UTF8.self)
        XCTAssertTrue(body.contains("name=\"sampled_at\"\r\n\r\n1000.0"))
        XCTAssertTrue(body.contains("name=\"sequence\"\r\n\r\n7"))
        XCTAssertFalse(body.contains(token))
    }
    func testMemoryOnlyCredentialsClearOnOriginChange() throws {
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        try configuration.save("https://backend.example")
        try configuration.joinSession(id: UUID().uuidString, token: String(repeating:"t",count:43))
        XCTAssertNotNil(configuration.streamingCredentials)
        try configuration.save("https://other.example")
        XCTAssertNil(configuration.streamingCredentials)
    }
    func testAudioOnlyStreamBodyKeepsOriginalSnapshotEncodingAvailable() {
        let audio = Data("audio-fixture".utf8), jpeg = Data("jpeg-fixture".utf8)
        let current = String(decoding: AssistantAPIClient.multipart(audio: audio, jpeg: jpeg, boundary:"test", includeImage:false), as:UTF8.self)
        XCTAssertTrue(current.contains("audio-fixture")); XCTAssertFalse(current.contains("jpeg-fixture"))
        XCTAssertTrue(String(decoding:AssistantAPIClient.multipart(audio:audio,jpeg:jpeg,boundary:"test"),as:UTF8.self).contains("jpeg-fixture"))
    }
}

@MainActor
private final class StreamPermission { var authorized = false }

@MainActor
private struct GrantedStreamingCameraAccess: CameraAccess {
    var authorization: AVAuthorizationStatus { .authorized }
    func requestPermission() async -> Bool { true }
}
private final class StreamingCameraController: CameraSessionControlling, @unchecked Sendable {
    let session = AVCaptureSession() // Empty test session; never starts hardware.
    let pipeline = CameraFramePipeline()
    var latestFrame: CameraFrame? { pipeline.latestFrame }
    var latestStreamingFrame: StreamingFrame? { pipeline.latestStreamingFrame }
    var starts = 0, stops = 0
    func start(report: @escaping @Sendable (CameraStatus) -> Void) { starts += 1; pipeline.begin(); report(.running) }
    func stop() { stops += 1; pipeline.end() }
}

private final class StreamTestClock: @unchecked Sendable {
    private let lock = NSLock()
    private var value: TimeInterval = 10
    func now() -> TimeInterval { lock.withLock { value } }
    func set(_ value: TimeInterval) { lock.withLock { self.value = value } }
}
private final class StreamSlot: CameraFrameSource, @unchecked Sendable {
    private let lock = NSLock()
    private var frame: StreamingFrame?
    var latestStreamingFrame: StreamingFrame? { lock.withLock { frame } }
    func publish(_ sequence: UInt64, time: TimeInterval = 10, bytes: Data = Data([1]), width: Int = 16) {
        let image = CameraFrame(jpegData: bytes, receivedAt: Date(), presentationTimeSeconds: Double(sequence), width: width, height: 16)
        lock.withLock { frame = StreamingFrame(sequence: sequence, capturedUptime: time, image: image) }
    }
}
private struct StreamGate: Sendable {
    let stream: AsyncStream<Void>
    let continuation: AsyncStream<Void>.Continuation
    init() { (stream, continuation) = AsyncStream.makeStream(bufferingPolicy: .bufferingNewest(1)) }
    func open() { continuation.yield(()) }
    func wait() async throws {
        var iterator = stream.makeAsyncIterator()
        guard await iterator.next() != nil else { throw CancellationError() }
        try Task.checkCancellation()
    }
}
private actor ControlledFrameTransport: FrameStreamingTransport {
    nonisolated let connectGate = StreamGate(), sendGate = StreamGate(), closeGate = StreamGate()
    let holdConnect: Bool, holdSend: Bool, holdClose: Bool, failConnect: Bool, failSend: Bool
    private(set) var connects = 0, closes = 0, sends = 0, activeSends = 0, maxActiveSends = 0
    private(set) var started: [UInt64] = [], delivered: [UInt64] = []
    init(connect: Bool = false, send: Bool = false, close: Bool = false,
         failConnect: Bool = false, failSend: Bool = false) {
        holdConnect = connect; holdSend = send; holdClose = close
        self.failConnect = failConnect; self.failSend = failSend
    }
    func connect() async throws {
        connects += 1
        if holdConnect { try await connectGate.wait() }
        try Task.checkCancellation()
        if failConnect { throw FrameStreamingError.connection }
    }
    func send(_ frame: StreamingFrame) async throws {
        try Task.checkCancellation()
        let sequence = frame.sequence
        sends += 1; started.append(sequence); activeSends += 1
        maxActiveSends = max(maxActiveSends, activeSends)
        defer { activeSends -= 1 }
        if holdSend { try await sendGate.wait() }
        try Task.checkCancellation()
        if failSend { throw FrameStreamingError.delivery }
        delivered.append(sequence)
    }
    func disconnect() async {
        closes += 1
        if holdClose {
            let gate = closeGate
            await Task.detached { try? await gate.wait() }.value
        }
    }
}

@MainActor
final class CameraStreamingTests: XCTestCase {
    private func model(_ source: any CameraFrameSource, _ transport: any FrameStreamingTransport,
                       clock: StreamTestClock = StreamTestClock(), permission: @escaping @MainActor () -> Bool = { true }) -> CameraStreamingModel {
        let model = CameraStreamingModel(source: source, transportFactory: { transport },
            uptime: { clock.now() }, pollInterval: .milliseconds(1), permission: permission)
        model.cameraStatusChanged(.running)
        return model
    }
    private func eventually(_ predicate: @escaping @MainActor () async -> Bool,
                            file: StaticString = #filePath, line: UInt = #line) async throws {
        for _ in 0..<1000 {
            if await predicate() { return }
            try await Task.sleep(for: .milliseconds(2))
        }
        XCTFail("Streaming condition did not complete", file: file, line: line)
    }
    private func stop(_ model: CameraStreamingModel) async throws {
        model.stop()
        try await eventually { model.state == .idle }
    }
    func testPreviewHandoffReusesSessionWithoutRestartingCapture() async throws {
        let controller = StreamingCameraController()
        let camera = CameraManager(access: GrantedStreamingCameraAccess(), controller: controller, isSimulator: false)
        camera.start(); try await eventually { camera.status == .running }
        let original = CameraPreview(session: camera.session).makePreviewView()
        XCTAssertTrue(original.previewLayer.session === controller.session)
        CameraPreview.dismantleUIView(original, coordinator: ())
        XCTAssertNil(original.previewLayer.session)
        let sheetPreview = CameraPreview(session: camera.session).makePreviewView()
        XCTAssertTrue(sheetPreview.previewLayer.session === controller.session)
        let stream = model(camera.frameSource, ControlledFrameTransport())
        stream.start(); try await eventually { stream.state == .streaming }
        try await stop(stream)
        XCTAssertEqual(camera.status, .running)
        XCTAssertTrue(sheetPreview.previewLayer.session === controller.session)
        CameraPreview.dismantleUIView(sheetPreview, coordinator: ())
        let returned = CameraPreview(session: camera.session).makePreviewView()
        XCTAssertTrue(returned.previewLayer.session === controller.session)
        XCTAssertEqual(controller.starts, 1)
        XCTAssertEqual(controller.stops, 0)
        camera.stop()
    }
    func testStreamingFailureKeepsPreviewSessionAttached() async throws {
        let controller = StreamingCameraController()
        let camera = CameraManager(access: GrantedStreamingCameraAccess(), controller: controller, isSimulator: false)
        camera.start(); try await eventually { camera.status == .running }
        let preview = CameraPreview(session: camera.session).makePreviewView()
        let stream = model(camera.frameSource, ControlledFrameTransport(failConnect: true))
        stream.start(); try await eventually { stream.state == .failed }
        XCTAssertTrue(preview.previewLayer.session === controller.session)
        XCTAssertEqual(camera.status, .running)
        XCTAssertEqual(controller.starts, 1)
        XCTAssertEqual(controller.stops, 0)
        camera.stop()
    }
    func testProductionIsDisabledWithoutAnyTransport() {
        let model = CameraStreamingModel(source: StreamSlot())
        model.cameraStatusChanged(.running)
        XCTAssertFalse(model.canStart)
        XCTAssertFalse(model.isDevelopmentMock)
        model.start()
        XCTAssertEqual(model.state, .failed)
        XCTAssertTrue(model.errorMessage!.contains("contract"))
        XCTAssertEqual(model.delivered, 0)
    }
    func testExplicitStartTransitionsAndDuplicateConnectionPrevention() async throws {
        let transport = ControlledFrameTransport(connect: true), source = StreamSlot()
        var factories = 0
        let model = CameraStreamingModel(source: source, transportFactory: { factories += 1; return transport })
        model.cameraStatusChanged(.running)
        XCTAssertEqual(model.state, .idle)
        XCTAssertEqual(factories, 0)
        model.start(); model.start()
        XCTAssertEqual(model.state, .connecting)
        try await eventually { await transport.connects == 1 }
        XCTAssertEqual(factories, 1)
        transport.connectGate.open()
        try await eventually { model.state == .streaming }
        model.start()
        XCTAssertEqual(factories, 1)
        try await stop(model)
        let closes = await transport.closes
        XCTAssertEqual(closes, 1)
    }
    func testBoundedLatestSlotDropsBacklogAndKeepsSendSerial() async throws {
        let source = StreamSlot(), transport = ControlledFrameTransport(send: true)
        let model = model(source, transport)
        model.start(); try await eventually { model.state == .streaming }
        source.publish(1)
        try await eventually { await transport.sends == 1 }
        for sequence in 2...10_000 { source.publish(UInt64(sequence)) }
        XCTAssertEqual(source.latestStreamingFrame?.sequence, 10_000)
        let before = await transport.sends
        XCTAssertEqual(before, 1)
        transport.sendGate.open()
        try await eventually { await transport.sends == 2 }
        let started = await transport.started
        XCTAssertEqual(started, [1, 10_000])
        transport.sendGate.open()
        try await eventually { model.delivered == 2 }
        XCTAssertEqual(model.dropped, 9_998)
        let maximum = await transport.maxActiveSends
        XCTAssertEqual(maximum, 1)
        try await stop(model)
    }
    func testFramesCollectedDuringConnectAreReplacedByNewest() async throws {
        let source = StreamSlot(), transport = ControlledFrameTransport(connect: true)
        let model = model(source, transport)
        model.start(); try await eventually { await transport.connects == 1 }
        source.publish(1); source.publish(2); source.publish(3)
        transport.connectGate.open()
        try await eventually { model.delivered == 1 }
        let sequences = await transport.delivered
        XCTAssertEqual(sequences, [3])
        try await stop(model)
    }
    func testOldPreStartFutureAndStaleSamplesAreNotDelivered() async throws {
        let source = StreamSlot(), transport = ControlledFrameTransport(), clock = StreamTestClock()
        source.publish(1, time: 9)
        let model = model(source, transport, clock: clock)
        model.start(); try await eventually { model.state == .streaming }
        source.publish(2, time: 9.99)
        try await eventually { model.dropped == 1 }
        source.publish(3, time: 11)
        try await eventually { model.dropped == 2 }
        clock.set(20); source.publish(4, time: 17)
        try await eventually { model.dropped == 3 }
        source.publish(5, time: 20)
        try await eventually { model.delivered == 1 }
        let sequences = await transport.delivered
        XCTAssertEqual(sequences, [5])
        try await stop(model)
    }
    func testDuplicateAndOutOfOrderSamplesAreNotResent() async throws {
        let source = StreamSlot(), transport = ControlledFrameTransport(), model: CameraStreamingModel
        model = self.model(source, transport)
        model.start(); try await eventually { model.state == .streaming }
        source.publish(2); try await eventually { model.delivered == 1 }
        source.publish(1)
        try await Task.sleep(for: .milliseconds(20))
        XCTAssertEqual(model.delivered, 1)
        source.publish(3); try await eventually { model.delivered == 2 }
        let sequences = await transport.delivered
        XCTAssertEqual(sequences, [2, 3])
        try await stop(model)
    }
    func testEmptyOversizeAndInvalidDimensionsDropBeforeTransport() async throws {
        let source = StreamSlot(), transport = ControlledFrameTransport(), model: CameraStreamingModel
        model = self.model(source, transport)
        model.start(); try await eventually { model.state == .streaming }
        source.publish(1, bytes: Data()); try await eventually { model.dropped == 1 }
        source.publish(2, bytes: Data(repeating: 0, count: SnapshotValidation.maxBytes + 1))
        try await eventually { model.dropped == 2 }
        source.publish(3, width: 0); try await eventually { model.dropped == 3 }
        source.publish(4, width: Int.max); try await eventually { model.dropped == 4 }
        let sends = await transport.sends
        XCTAssertEqual(sends, 0)
        try await stop(model)
    }
    func testStopCancelsConnectingAndDisconnectsExactlyOnce() async throws {
        let transport = ControlledFrameTransport(connect: true)
        // Use a held connection to prove cancellation wakes the transport wait.
        let held = self.model(StreamSlot(), transport)
        held.start(); try await eventually { await transport.connects == 1 }
        held.stop(); held.stop()
        XCTAssertEqual(held.state, .stopping)
        try await eventually { held.state == .idle }
        let closes = await transport.closes
        XCTAssertEqual(closes, 1)
    }
    func testNoRestartUntilDisconnectFinishes() async throws {
        let transport = ControlledFrameTransport(close: true), source = StreamSlot()
        defer { transport.closeGate.open() }
        var factories = 0
        let model = CameraStreamingModel(source: source, transportFactory: { factories += 1; return transport })
        model.cameraStatusChanged(.running); model.start()
        try await eventually { model.state == .streaming }
        model.stop(); try await eventually { await transport.closes == 1 }
        XCTAssertEqual(model.state, .stopping)
        model.start(); XCTAssertEqual(factories, 1)
        transport.closeGate.open(); try await eventually { model.state == .idle }
    }
    func testConnectionAndDeliveryFailuresAreSanitizedAndCleaned() async throws {
        for delivery in [false, true] {
            let transport = ControlledFrameTransport(failConnect: !delivery, failSend: delivery), source = StreamSlot()
            let model = model(source, transport)
            model.start()
            if delivery {
                try await eventually { model.state == .streaming }; source.publish(1)
            }
            try await eventually { model.state == .failed }
            XCTAssertTrue(model.canStart)
            XCTAssertEqual(model.errorMessage, "The development mock could not stream. Retry to start a new mock session.")
            let closes = await transport.closes
            XCTAssertEqual(closes, 1)
        }
    }
    func testRetryCreatesFreshSessionAndDoesNotReplayPreviousSample() async throws {
        let source = StreamSlot(), first = ControlledFrameTransport(failConnect: true), second = ControlledFrameTransport()
        var factories = 0
        let model = CameraStreamingModel(source: source, transportFactory: {
            factories += 1; return factories == 1 ? first : second
        }, uptime: { 10 }, pollInterval: .milliseconds(1))
        model.cameraStatusChanged(.running); model.start()
        try await eventually { model.state == .failed }
        source.publish(1)
        model.start(); try await eventually { model.state == .streaming }
        source.publish(2); try await eventually { model.delivered == 1 }
        let delivered = await second.delivered
        XCTAssertEqual(delivered, [2]); XCTAssertEqual(factories, 2)
        try await stop(model)
    }
    func testBackgroundNavigationAndCameraLossCancelHeldSend() async throws {
        for action in ["background", "navigation", "denied", "restricted", "interrupted", "failed"] {
            let transport = ControlledFrameTransport(send: true), source = StreamSlot(), model: CameraStreamingModel
            model = self.model(source, transport)
            model.start(); try await eventually { model.state == .streaming }
            source.publish(1); try await eventually { await transport.sends == 1 }
            switch action {
            case "background": model.becameInactive()
            case "navigation": model.leaveCamera()
            default: model.cameraStatusChanged(CameraStatus(rawValue: action)!)
            }
            try await eventually { model.state == .idle }
            let receipts = await transport.delivered
            XCTAssertEqual(receipts, [])
            XCTAssertEqual(model.delivered, 0)
        }
    }
    func testConfigurationSaveAndClearStopWithoutAutomaticRestart() async throws {
        for clear in [false, true] {
            let source = StreamSlot(), transport = ControlledFrameTransport(send: true), model: CameraStreamingModel
            model = self.model(source, transport)
            let config = BackendConfiguration(store: MemoryBackendURLStore())
            try config.save("https://one.example")
            model.observe(configuration: config); model.start()
            try await eventually { model.state == .streaming }
            source.publish(1); try await eventually { await transport.sends == 1 }
            if clear { config.clear() } else { try config.save("https://two.example") }
            XCTAssertEqual(model.state, .stopping)
            try await eventually { model.state == .idle }
            model.cameraStatusChanged(.running)
            try await Task.sleep(for: .milliseconds(10))
            XCTAssertEqual(model.state, .idle)
            let connects = await transport.connects
            XCTAssertEqual(connects, 1)
        }
    }
    func testPermissionMustBeGrantedAtStartAndBeforeSending() async throws {
        let transport = ControlledFrameTransport(), source = StreamSlot()
        let permission = StreamPermission()
        let model = model(source, transport, permission: { permission.authorized })
        model.start(); XCTAssertEqual(model.state, .failed)
        let connects = await transport.connects
        XCTAssertEqual(connects, 0)
        permission.authorized = true; model.start(); try await eventually { model.state == .streaming }
        permission.authorized = false; source.publish(1)
        try await eventually { model.state == .idle }
        let sends = await transport.sends
        XCTAssertEqual(sends, 0)
    }
    func testDeinitCancelsWorkerWithoutRetainingModel() async throws {
        let transport = ControlledFrameTransport(connect: true), source = StreamSlot()
        var model: CameraStreamingModel? = self.model(source, transport)
        let isReleased = { [weak model] in model == nil }
        model?.start(); try await eventually { await transport.connects == 1 }
        model = nil
        XCTAssertTrue(isReleased())
        try await eventually { await transport.closes == 1 }
    }
    func testMockStoresOnlyBoundedMetadataReceipts() async throws {
        let mock = MockFrameStreamingTransport(configuration: .init(connectDelay: .zero, sendDelay: .zero))
        try await mock.connect()
        let source = StreamSlot()
        for index in 1...80 {
            source.publish(UInt64(index)); try await mock.send(source.latestStreamingFrame!)
        }
        let receipts = await mock.receipts, count = await mock.delivered
        XCTAssertEqual(count, 80); XCTAssertEqual(receipts.count, 64)
        XCTAssertEqual(receipts.first?.sequence, 17); XCTAssertEqual(receipts.last?.sequence, 80)
        await mock.disconnect()
        let connected = await mock.isConnected
        XCTAssertFalse(connected)
    }
    func testExistingPipelineFeedsStreamingWithoutConsumingSnapshots() async throws {
        let controller = StreamingCameraController(), transport = ControlledFrameTransport(), clock = StreamTestClock()
        let camera = CameraManager(access: GrantedStreamingCameraAccess(), controller: controller, isSimulator: false)
        camera.start(); try await eventually { camera.status == .running }
        let pipeline = controller.pipeline
        XCTAssertTrue(camera.session === controller.session)
        XCTAssertTrue((camera.frameSource as AnyObject) === controller)
        let model = model(camera.frameSource, transport, clock: clock)
        model.start(); try await eventually { model.state == .streaming }
        pipeline.process(try sample(), uptime: 10, receivedAt: Date())
        let original = try XCTUnwrap(pipeline.latestFrame)
        try await eventually { model.delivered == 1 }
        XCTAssertEqual(pipeline.latestFrame?.jpegData, original.jpegData)
        XCTAssertEqual(pipeline.latestStreamingFrame?.image.jpegData, original.jpegData)
        clock.set(11)
        pipeline.process(try sample(), uptime: 11, receivedAt: Date())
        try await eventually { model.delivered == 2 }
        try await stop(model)
        XCTAssertNotNil(pipeline.latestFrame) // Stopping streaming does not stop capture.
        XCTAssertNotNil(camera.latestFrame)
        camera.stop(); XCTAssertNil(pipeline.latestStreamingFrame)
        camera.start(); try await eventually { camera.status == .running }
        clock.set(12)
        pipeline.process(try sample(), uptime: 12, receivedAt: Date())
        XCTAssertEqual(pipeline.latestStreamingFrame?.sequence, 3)
        XCTAssertTrue(camera.session === controller.session)
        camera.stop()
    }
    private func sample() throws -> CMSampleBuffer {
        var pixel: CVPixelBuffer?
        XCTAssertEqual(CVPixelBufferCreate(kCFAllocatorDefault, 16, 16, kCVPixelFormatType_32BGRA,
            [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &pixel), kCVReturnSuccess)
        let bufferPixel = try XCTUnwrap(pixel)
        CVPixelBufferLockBaseAddress(bufferPixel, [])
        if let base = CVPixelBufferGetBaseAddress(bufferPixel) { memset(base, 127, CVPixelBufferGetBytesPerRow(bufferPixel) * 16) }
        CVPixelBufferUnlockBaseAddress(bufferPixel, [])
        var format: CMVideoFormatDescription?
        XCTAssertEqual(CMVideoFormatDescriptionCreateForImageBuffer(allocator: kCFAllocatorDefault,
            imageBuffer: bufferPixel, formatDescriptionOut: &format), noErr)
        var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: .zero, decodeTimeStamp: .invalid)
        var buffer: CMSampleBuffer?
        XCTAssertEqual(CMSampleBufferCreateReadyWithImageBuffer(allocator: kCFAllocatorDefault, imageBuffer: bufferPixel,
            formatDescription: try XCTUnwrap(format), sampleTiming: &timing, sampleBufferOut: &buffer), noErr)
        return try XCTUnwrap(buffer)
    }
}
