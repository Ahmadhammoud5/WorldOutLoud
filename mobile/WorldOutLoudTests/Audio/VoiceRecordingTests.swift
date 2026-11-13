@preconcurrency import AVFoundation
import Combine
import CoreImage
import XCTest
@testable import WorldOutLoud

@MainActor
private final class VoiceAccess: MicrophoneAccess {
    var permission: MicrophonePermission
    var requests = 0
    var pending: CheckedContinuation<Bool, Never>?
    init(_ permission: MicrophonePermission = .granted) { self.permission = permission }
    func request() async -> Bool { requests += 1; return await withCheckedContinuation { pending = $0 } }
    func resolve(_ permission: MicrophonePermission) {
        self.permission = permission
        pending?.resume(returning: permission == .granted); pending = nil
    }
}

private actor VoiceDriver: AudioRecording {
    var starts = 0, stops = 0, cancels = 0
    var callback: (@Sendable (RecordingEvent) -> Void)?
    var current = RecordingProgress(duration: 3, sizeBytes: 1024)
    var failure: VoiceError?
    var cleanupFails = false
    var stopDuration: Double = 3
    var stopSize = 1024
    let url: URL
    init() { url = FileManager.default.temporaryDirectory.appendingPathComponent("voice-test-\(UUID()).m4a") }
    func start(events: @escaping @Sendable (RecordingEvent) -> Void) throws {
        starts += 1
        if let failure { throw failure }
        callback = events
        try Data("mock audio, never a real recording".utf8).write(to: url)
    }
    func progress() -> RecordingProgress { current }
    func stop() throws -> VoiceRecording {
        stops += 1
        if let failure { throw failure }
        return VoiceRecording(fileURL: url, duration: stopDuration, sizeBytes: stopSize, mimeType: "audio/mp4")
    }
    func cancel() throws {
        cancels += 1
        if cleanupFails { throw VoiceError.cleanup }
        if FileManager.default.fileExists(atPath: url.path) { try FileManager.default.removeItem(at: url) }
    }
    func event(_ event: RecordingEvent) { callback?(event) }
    func setProgress(duration: Double = 3, size: Int = 1024) { current = RecordingProgress(duration: duration, sizeBytes: size) }
    func setFailure(_ failure: VoiceError?) { self.failure = failure }
    func setCleanupFailure(_ failure: Bool) { cleanupFails = failure }
    func setResult(duration: Double = 3, size: Int = 1024) { stopDuration = duration; stopSize = size }
}

final class VoiceRecordingTests: XCTestCase {
    @MainActor
    func testCameraVoiceSelectsSnapshotOnlyOnRecordAndPairsStoppedAudio() async throws {
        let access = VoiceAccess(.notDetermined), driver = VoiceDriver()
        let frame = try makeCameraFrame()
        var selections = 0
        let model = VoiceRecordingModel(access: access, driver: driver, automaticallyMonitor: false,
            snapshotProvider: { selections += 1; return frame })
        XCTAssertTrue(model.isCameraQuestion)
        XCTAssertNil(model.snapshot); XCTAssertNil(model.cameraQuestion)
        XCTAssertEqual(selections, 0)
        model.requestPermission(); await Task.yield(); access.resolve(.granted)
        try await settle(model, state: .ready)
        XCTAssertEqual(selections, 0)
        let beforeRecord = await driver.starts
        XCTAssertEqual(beforeRecord, 0)
        model.record(); try await settle(model, state: .recording)
        XCTAssertEqual(selections, 1)
        XCTAssertEqual(model.snapshot?.jpegData, frame.jpegData)
        XCTAssertNil(model.cameraQuestion)
        model.stop(); try await settle(model, state: .stopped)
        let draft = try XCTUnwrap(model.cameraQuestion)
        XCTAssertEqual(draft.snapshot.jpegData, frame.jpegData)
        XCTAssertEqual(draft.audio.fileURL, driver.url)
        XCTAssertEqual(draft.audio, model.recording)
        model.leave(); try await settle(model, state: .ready)
        XCTAssertNil(model.snapshot); XCTAssertNil(model.cameraQuestion)
    }

    @MainActor
    func testCameraRecordAgainUsesANewSnapshot() async throws {
        let driver = VoiceDriver()
        var frame = try makeCameraFrame(width: 16)
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false,
            snapshotProvider: { frame })
        model.record(); try await settle(model, state: .recording)
        model.stop(); try await settle(model, state: .stopped)
        XCTAssertEqual(model.cameraQuestion?.snapshot.width, 16)
        frame = try makeCameraFrame(width: 24)
        // @Published sends synchronously before setting its property. Observers
        // must never see the replacement image with the previous stopped audio.
        let subscription = model.$state.sink { _ in
            if let draft = model.cameraQuestion { XCTAssertEqual(draft.snapshot.width, 16) }
        }
        model.record()
        subscription.cancel()
        try await settle(model, state: .recording)
        XCTAssertNil(model.cameraQuestion)
        model.stop(); try await settle(model, state: .stopped)
        XCTAssertEqual(model.cameraQuestion?.snapshot.width, 24)
        model.cancel(); try await settle(model, state: .ready)
        XCTAssertNil(model.snapshot)
    }

    @MainActor
    func testCameraCancelExitBackgroundAndInterruptionDiscardThePair() async throws {
        for action in ["cancel", "exit", "background", "interrupt", "failure"] {
            let driver = VoiceDriver(), frame = try makeCameraFrame()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false,
                snapshotProvider: { frame })
            model.record(); try await settle(model, state: .recording)
            if ["cancel", "exit", "background"].contains(action) {
                model.stop(); try await settle(model, state: .stopped)
                XCTAssertNotNil(model.cameraQuestion)
            }
            switch action {
            case "cancel": model.cancel()
            case "exit": model.leave()
            case "background": model.becameInactive()
            case "interrupt": await driver.event(.interrupted)
            default: await driver.event(.failed)
            }
            try await settle(model, state: ["background", "interrupt"].contains(action) ? .interrupted : action == "failure" ? .failed : .ready)
            XCTAssertNil(model.snapshot); XCTAssertNil(model.recording); XCTAssertNil(model.cameraQuestion)
            XCTAssertFalse(FileManager.default.fileExists(atPath: driver.url.path))
            await driver.event(.finished); await Task.yield()
            XCTAssertNil(model.cameraQuestion)
        }
    }

    @MainActor
    func testCameraMissingStaleOrInvalidFrameNeverStartsAudio() async throws {
        let frame = try makeCameraFrame()
        let stale = CameraFrame(jpegData: frame.jpegData, receivedAt: Date().addingTimeInterval(-10),
            presentationTimeSeconds: 0, width: frame.width, height: frame.height)
        let invalid = CameraFrame(jpegData: Data("invalid JPEG".utf8), receivedAt: Date(),
            presentationTimeSeconds: 0, width: 16, height: 24)
        for (value, error) in [(nil as CameraFrame?, AskError.missingFrame), (stale, .staleFrame), (invalid, .invalidImage)] {
            let driver = VoiceDriver()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false,
                snapshotProvider: { value })
            model.record(); try await settle(model, state: .failed)
            XCTAssertEqual(model.message, error.localizedDescription)
            let starts = await driver.starts
            XCTAssertEqual(starts, 0)
            XCTAssertNil(model.snapshot); XCTAssertNil(model.cameraQuestion)
        }
    }

    private func makeCameraFrame(width: Int = 16) throws -> CameraFrame {
        let image = CIImage(color: CIColor(red: 1, green: 0, blue: 0)).cropped(to: CGRect(x: 0, y: 0, width: width, height: 24))
        let data = try XCTUnwrap(CIContext().jpegRepresentation(of: image,
            colorSpace: try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB)), options: [:]))
        return CameraFrame(jpegData: data, receivedAt: Date(), presentationTimeSeconds: 0, width: width, height: 24)
    }

    @MainActor
    private func settle(_ model: VoiceRecordingModel, state: VoiceState) async throws {
        for _ in 0..<100 where model.state != state { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertEqual(model.state, state)
    }
    @MainActor
    func testPermissionStatesDoNotPromptOrRecordOnEntry() async throws {
        for (permission, state) in [(MicrophonePermission.notDetermined, VoiceState.permissionNeeded), (.granted, .ready), (.denied, .denied), (.restricted, .restricted)] {
            let access = VoiceAccess(permission), driver = VoiceDriver()
            let model = VoiceRecordingModel(access: access, driver: driver, automaticallyMonitor: false)
            model.refreshPermission()
            XCTAssertEqual(model.state, state)
            XCTAssertEqual(access.requests, 0)
            let starts = await driver.starts
            XCTAssertEqual(starts, 0)
            if permission != .granted { model.record(); XCTAssertEqual(model.state, state) }
        }
    }
    @MainActor
    func testPermissionRequestIsExplicitDeduplicatedAndGrantDoesNotRecord() async throws {
        let access = VoiceAccess(.notDetermined), driver = VoiceDriver()
        let model = VoiceRecordingModel(access: access, driver: driver, automaticallyMonitor: false)
        model.requestPermission(); model.requestPermission()
        await Task.yield()
        XCTAssertEqual(access.requests, 1)
        access.resolve(.granted)
        try await settle(model, state: .ready)
        let starts = await driver.starts
        XCTAssertEqual(starts, 0)
    }
    @MainActor
    func testDeniedPermissionAndReturnFromSettings() async throws {
        let access = VoiceAccess(.notDetermined)
        let model = VoiceRecordingModel(access: access, driver: VoiceDriver(), automaticallyMonitor: false)
        model.requestPermission(); await Task.yield(); access.resolve(.denied)
        try await settle(model, state: .denied)
        access.permission = .granted; model.refreshPermission()
        XCTAssertEqual(model.state, .ready)
    }
    @MainActor
    func testPermissionCompletionAfterExitDoesNotStart() async throws {
        let access = VoiceAccess(.notDetermined), driver = VoiceDriver()
        let model = VoiceRecordingModel(access: access, driver: driver, automaticallyMonitor: false)
        model.requestPermission(); await Task.yield(); model.leave(); access.resolve(.granted)
        try await settle(model, state: .ready)
        let starts = await driver.starts
        XCTAssertEqual(starts, 0)
    }
    @MainActor
    func testExplicitStartStopAndResultOwnership() async throws {
        let driver = VoiceDriver()
        let recorder = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        recorder.record(); try await settle(recorder, state: .recording)
        await recorder.checkProgress()
        XCTAssertEqual(recorder.elapsed, 3); XCTAssertEqual(recorder.remaining, 57)
        recorder.stop(); try await settle(recorder, state: .stopped)
        let url = driver.url
        XCTAssertEqual(recorder.recording?.fileURL, url)
        XCTAssertEqual(recorder.recording?.mimeType, "audio/mp4")
        XCTAssertTrue(FileManager.default.fileExists(atPath: url.path))
        recorder.leave(); try await settle(recorder, state: .ready)
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }
    @MainActor
    func testDuplicateStartAndStopAreIgnored() async throws {
        let driver = VoiceDriver()
        let recording = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        recording.record(); recording.record(); try await settle(recording, state: .recording)
        recording.record(); recording.stop(); recording.stop(); try await settle(recording, state: .stopped)
        let starts = await driver.starts, stops = await driver.stops
        XCTAssertEqual(starts, 1); XCTAssertEqual(stops, 1)
        recording.leave(); try await settle(recording, state: .ready)
    }
    @MainActor
    func testCancelDeletesAndRejectsLateEvents() async throws {
        let driver = VoiceDriver()
        let recording = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        recording.record(); try await settle(recording, state: .recording)
        recording.cancel(); try await settle(recording, state: .ready)
        await driver.event(.finished); await Task.yield()
        XCTAssertNil(recording.recording); XCTAssertEqual(recording.state, .ready)
        let url = driver.url
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }
    @MainActor
    func testMaximumDurationStopsAutomatically() async throws {
        let driver = VoiceDriver()
        let recording = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        recording.record(); try await settle(recording, state: .recording)
        await driver.setProgress(duration: 59.5)
        await recording.checkProgress(); try await settle(recording, state: .stopped)
        let stops = await driver.stops
        XCTAssertEqual(stops, 1)
        recording.leave(); try await settle(recording, state: .ready)
    }
    @MainActor
    func testMaximumSizeDiscardsFile() async throws {
        let driver = VoiceDriver()
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        model.record(); try await settle(model, state: .recording)
        await driver.setProgress(size: AudioRecordingLimits.maxBytes)
        await model.checkProgress(); try await settle(model, state: .failed)
        XCTAssertEqual(model.message, VoiceError.size.localizedDescription)
        let url = driver.url
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }
    @MainActor
    func testInterruptedAndFailedEventsDiscardWithoutAutomaticResume() async throws {
        for event in [RecordingEvent.interrupted, .failed] {
            let driver = VoiceDriver()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
            model.record(); try await settle(model, state: .recording)
            await driver.event(event)
            try await settle(model, state: event == .interrupted ? .interrupted : .failed)
            model.refreshPermission()
            let starts = await driver.starts, url = driver.url
            XCTAssertEqual(starts, 1); XCTAssertNil(model.recording)
            XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
        }
    }
    @MainActor
    func testNativeCompletionEventFinalizesResult() async throws {
        let driver = VoiceDriver()
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        model.record(); try await settle(model, state: .recording)
        await driver.event(.finished); try await settle(model, state: .stopped)
        XCTAssertNotNil(model.recording)
        model.leave(); try await settle(model, state: .ready)
    }
    @MainActor
    func testBackgroundDeletesBothActiveAndStoppedAudio() async throws {
        for stopped in [false, true] {
            let driver = VoiceDriver()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
            model.record(); try await settle(model, state: .recording)
            if stopped { model.stop(); try await settle(model, state: .stopped) }
            model.becameInactive(); try await settle(model, state: .interrupted)
            let url = driver.url
            XCTAssertFalse(FileManager.default.fileExists(atPath: url.path)); XCTAssertNil(model.recording)
        }
    }
    @MainActor
    func testSessionStartAndStopErrorsAreSanitizedAndCleaned() async throws {
        for failOnStart in [false, true] {
            let driver = VoiceDriver()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
            if failOnStart { await driver.setFailure(.session) }
            model.record()
            if !failOnStart {
                try await settle(model, state: .recording)
                await driver.setFailure(.session); model.stop()
            }
            try await settle(model, state: .failed)
            XCTAssertEqual(model.message, VoiceError.session.localizedDescription)
            let url = driver.url
            XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
        }
    }
    @MainActor
    func testInvalidEmptyOversizeAndLongResultsAreRejected() async throws {
        for (duration, size, expected) in [(0.0, 1024, VoiceError.invalidFile), (.nan, 1024, .invalidFile), (61, 1024, .duration), (3, 0, .invalidFile), (3, AudioRecordingLimits.maxBytes + 1, .size)] {
            let driver = VoiceDriver()
            let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
            await driver.setResult(duration: duration, size: size)
            model.record(); try await settle(model, state: .recording)
            model.stop(); try await settle(model, state: .failed)
            XCTAssertEqual(model.message, expected.localizedDescription)
        }
    }
    @MainActor
    func testRecordAgainReplacesStoppedResult() async throws {
        let driver = VoiceDriver()
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        for _ in 0..<2 {
            model.record(); try await settle(model, state: .recording)
            XCTAssertNil(model.recording)
            model.stop(); try await settle(model, state: .stopped)
        }
        let starts = await driver.starts
        XCTAssertEqual(starts, 2)
        model.cancel(); try await settle(model, state: .ready)
    }
    @MainActor
    func testImmediateExitWhileStartingCannotPublishRecording() async throws {
        let driver = VoiceDriver()
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        model.record(); model.leave(); try await settle(model, state: .ready)
        await Task.yield()
        let url = driver.url
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path)); XCTAssertNil(model.recording)
    }

    @MainActor
    func testCleanupFailureIsReportedAndCanBeRetried() async throws {
        let driver = VoiceDriver()
        let model = VoiceRecordingModel(access: VoiceAccess(), driver: driver, automaticallyMonitor: false)
        model.record(); try await settle(model, state: .recording)
        await driver.setCleanupFailure(true)
        model.cancel(); try await settle(model, state: .failed)
        XCTAssertEqual(model.message, VoiceError.cleanup.localizedDescription)
        XCTAssertTrue(FileManager.default.fileExists(atPath: driver.url.path))
        await driver.setCleanupFailure(false)
        model.cancel(); try await settle(model, state: .ready)
        XCTAssertFalse(FileManager.default.fileExists(atPath: driver.url.path))
    }

    func testValidatorAcceptsSyntheticAACAndReturnsMetadata() throws {
        let url = temporaryURL()
        defer { try? FileManager.default.removeItem(at: url) }
        try writeAAC(url, seconds: 0.5)
        let result = try AudioRecordingLimits.validate(url)
        XCTAssertEqual(result.fileURL, url); XCTAssertEqual(result.mimeType, "audio/mp4")
        XCTAssertGreaterThan(result.duration, 0); XCTAssertLessThan(result.duration, 1)
        XCTAssertGreaterThan(result.sizeBytes, 0)
    }
    func testValidatorRejectsMissingEmptyCorruptAndOversizeFiles() throws {
        let url = temporaryURL()
        defer { try? FileManager.default.removeItem(at: url) }
        XCTAssertThrowsError(try AudioRecordingLimits.validate(url))
        for data in [Data(), Data("corrupt".utf8), Data(repeating: 0, count: AudioRecordingLimits.maxBytes + 1)] {
            try data.write(to: url)
            XCTAssertThrowsError(try AudioRecordingLimits.validate(url))
        }
    }
    func testValidatorRejectsLongAACAndWrongEncoding() throws {
        let url = temporaryURL()
        defer { try? FileManager.default.removeItem(at: url) }
        try writeAAC(url, seconds: 61)
        XCTAssertThrowsError(try AudioRecordingLimits.validate(url)) { XCTAssertEqual($0 as? VoiceError, .duration) }
        try FileManager.default.removeItem(at: url)
        let settings: [String: Any] = [AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000.0, AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: 16]
        let wav = url.deletingPathExtension().appendingPathExtension("wav")
        defer { try? FileManager.default.removeItem(at: wav) }
        let file = try AVAudioFile(forWriting: wav, settings: settings)
        XCTAssertThrowsError(try AudioRecordingLimits.validate(file.url))
    }
    private func temporaryURL() -> URL { FileManager.default.temporaryDirectory.appendingPathComponent("voice-fixture-\(UUID()).m4a") }
    private func writeAAC(_ url: URL, seconds: Double) throws {
        let file = try AVAudioFile(forWriting: url, settings: AudioRecordingLimits.settings)
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(seconds * 16000)))
        buffer.frameLength = buffer.frameCapacity
        let samples = try XCTUnwrap(buffer.floatChannelData)[0]
        for i in 0..<Int(buffer.frameLength) { samples[i] = 0 } // Synthetic silence, no microphone.
        try file.write(from: buffer)
    }
}
