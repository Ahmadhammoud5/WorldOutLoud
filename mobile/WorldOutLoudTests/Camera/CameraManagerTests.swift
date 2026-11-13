@preconcurrency import AVFoundation
import XCTest
@testable import WorldOutLoud

@MainActor
private final class FakeAccess: CameraAccess {
    var authorization: AVAuthorizationStatus
    var requests = 0
    var continuation: CheckedContinuation<Bool, Never>?

    init(_ status: AVAuthorizationStatus) { authorization = status }
    func requestPermission() async -> Bool {
        requests += 1
        return await withCheckedContinuation { continuation = $0 }
    }
    func resolve(_ granted: Bool) {
        authorization = granted ? .authorized : .denied
        continuation?.resume(returning: granted)
        continuation = nil
    }
}

// Tests call this fake on the main actor only; it never runs a real session.
private final class FakeSession: CameraSessionControlling, @unchecked Sendable {
    let session = AVCaptureSession()
    var latestFrame: CameraFrame? { nil }
    var reports: [@Sendable (CameraStatus) -> Void] = []
    var stops = 0
    func start(report: @escaping @Sendable (CameraStatus) -> Void) { reports.append(report) }
    func stop() { stops += 1 }
}

final class CameraManagerTests: XCTestCase {
    @MainActor
    func testAuthorizedStartIsIdempotentAndStopInvalidatesCallbacks() async throws {
        let access = FakeAccess(.authorized), session = FakeSession()
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        manager.start()
        XCTAssertEqual(session.reports.count, 1)
        XCTAssertEqual(access.requests, 0)
        session.reports[0](.running)
        try await settle()
        XCTAssertEqual(manager.status, .running)
        manager.stop()
        session.reports[0](.running)
        try await settle()
        XCTAssertEqual(manager.status, .stopped)
        XCTAssertEqual(session.stops, 1)
    }

    @MainActor
    func testDeniedAndRestrictedNeverStartOrPrompt() {
        for (authorization, expected) in [(AVAuthorizationStatus.denied, CameraStatus.denied), (.restricted, .restricted)] {
            let access = FakeAccess(authorization), session = FakeSession()
            let manager = CameraManager(access: access, controller: session, isSimulator: false)
            manager.start()
            XCTAssertEqual(manager.status, expected)
            XCTAssertEqual(access.requests, 0)
            XCTAssertTrue(session.reports.isEmpty)
        }
    }

    @MainActor
    func testPermissionGrantStartsOnce() async throws {
        let access = FakeAccess(.notDetermined), session = FakeSession()
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        XCTAssertEqual(manager.status, .requestingPermission)
        try await settle()
        XCTAssertEqual(access.requests, 1)
        // The system may expose authorization before the async request resumes.
        access.authorization = .authorized
        manager.stop()
        manager.start()
        XCTAssertTrue(session.reports.isEmpty)
        access.resolve(true)
        try await settle()
        XCTAssertEqual(session.reports.count, 1)
        XCTAssertEqual(manager.status, .starting)
    }

    @MainActor
    func testLeavingDuringPermissionRequestNeverStartsLater() async throws {
        let access = FakeAccess(.notDetermined), session = FakeSession()
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        try await settle()
        manager.stop()
        access.resolve(true)
        try await settle()
        XCTAssertTrue(session.reports.isEmpty)
        XCTAssertEqual(manager.status, .stopped)
    }

    @MainActor
    func testPermissionDenialPublishesDeniedWithoutStarting() async throws {
        let access = FakeAccess(.notDetermined), session = FakeSession()
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        try await settle()
        access.resolve(false)
        try await settle()
        XCTAssertEqual(manager.status, .denied)
        XCTAssertTrue(session.reports.isEmpty)
    }

    @MainActor
    func testRetryIgnoresOldSessionEvents() async throws {
        let session = FakeSession()
        let manager = CameraManager(access: FakeAccess(.authorized), controller: session, isSimulator: false)
        manager.start()
        manager.retry()
        XCTAssertEqual(session.reports.count, 2)
        session.reports[1](.running)
        session.reports[0](.failed)
        try await settle()
        XCTAssertEqual(manager.status, .running)
    }

    @MainActor
    func testRuntimeFailureCanRetryWithoutPromptingAgain() async throws {
        let session = FakeSession(), access = FakeAccess(.authorized)
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        session.reports[0](.failed)
        try await settle()
        XCTAssertEqual(manager.status, .failed)
        manager.retry()
        session.reports[1](.running)
        try await settle()
        XCTAssertEqual(manager.status, .running)
        XCTAssertEqual(access.requests, 0)
    }

    @MainActor
    func testPermissionSheetReentryReusesOutstandingRequest() async throws {
        let access = FakeAccess(.notDetermined), session = FakeSession()
        let manager = CameraManager(access: access, controller: session, isSimulator: false)
        manager.start()
        try await settle()
        manager.stop()
        manager.start()
        try await settle()
        XCTAssertEqual(access.requests, 1)
        access.resolve(true)
        try await settle()
        XCTAssertEqual(session.reports.count, 1)
        XCTAssertEqual(manager.status, .starting)
    }

    @MainActor
    func testSimulatorDoesNotRequestPermissionOrStartHardware() {
        let session = FakeSession(), access = FakeAccess(.notDetermined)
        let manager = CameraManager(access: access, controller: session, isSimulator: true)
        manager.start()
        XCTAssertEqual(manager.status, .simulator)
        XCTAssertEqual(access.requests, 0)
        XCTAssertTrue(session.reports.isEmpty)
    }

    @MainActor
    private func settle() async throws { try await Task.sleep(for: .milliseconds(30)) }
}
