import XCTest

final class StreamingUITests: XCTestCase {
    @MainActor
    private func reveal(_ app: XCUIApplication, _ element: XCUIElement) {
        let streamingControls = app.scrollViews["streaming.controls"]
        let controls = streamingControls.exists ? streamingControls : app.scrollViews.firstMatch
        for _ in 0..<16 where !element.isHittable {
            let down = element.exists && element.frame.midY < controls.frame.midY
            let start = controls.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: down ? 0.35 : 0.75))
            let end = controls.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: down ? 0.75 : 0.35))
            start.press(forDuration: 0.1, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.1)
        }
        if !element.isHittable {
            let screenshot = XCTAttachment(screenshot: app.screenshot()); screenshot.lifetime = .keepAlways; add(screenshot)
            let hierarchy = XCTAttachment(string: app.debugDescription); hierarchy.lifetime = .keepAlways; add(hierarchy)
        }
        XCTAssertTrue(element.isHittable)
    }
    @MainActor
    private func tap(_ app: XCUIApplication, _ id: String) {
        let element = app.buttons[id]; reveal(app, element); element.tap()
    }
    @MainActor
    private func expect(_ app: XCUIApplication, _ status: String) {
        let element = app.staticTexts["streaming.status"]
        expectation(for: NSPredicate(format: "label == %@", status), evaluatedWith: element)
        waitForExpectations(timeout: 8)
        // Simulator verifies the preview surface/permission fallback remains in
        // the hierarchy, not that it supplies real camera pixels.
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "streaming.preview").firstMatch.exists)
    }
    @MainActor
    private func open(_ mode: String? = nil, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        if let mode { app.launchArguments += ["--streaming-diagnostics", mode] }
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        tap(app, "opening.startCamera")
        XCTAssertTrue(app.buttons["camera.streaming"].waitForExistence(timeout: 5))
        app.buttons["camera.streaming"].tap()
        XCTAssertTrue(app.staticTexts["streaming.status"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "streaming.preview").firstMatch.exists)
        return app
    }
    @MainActor
    func testPreviewSurfaceSurvivesLandscapeAndTransportStop() throws {
        let app = open("success")
        defer { XCUIDevice.shared.orientation = .portrait }
        XCUIDevice.shared.orientation = .landscapeLeft
        tap(app, "streaming.start"); expect(app, "Mock streaming — no network")
        tap(app, "streaming.stop"); expect(app, "Mock idle")
        reveal(app, app.descendants(matching: .any).matching(identifier: "streaming.preview").firstMatch)
        XCTAssertGreaterThanOrEqual(app.descendants(matching: .any).matching(identifier: "streaming.preview").firstMatch.frame.height, 90)
        tap(app, "streaming.back")
        XCTAssertTrue(app.buttons["camera.question"].exists)
    }
    @MainActor
    func testNormalBuildDisablesUnverifiedStreaming() throws {
        let app = open()
        expect(app, "Network streaming unavailable")
        reveal(app, app.buttons["streaming.start"])
        XCTAssertFalse(app.buttons["streaming.start"].isEnabled)
        XCTAssertFalse(app.buttons["streaming.stop"].isEnabled)
        XCTAssertFalse(app.staticTexts["streaming.disclaimer"].exists)
        XCTAssertTrue(app.staticTexts["streaming.unavailable"].label.contains("no verified"))
        try app.performAccessibilityAudit()
        tap(app, "streaming.back")
        XCTAssertTrue(app.buttons["camera.question"].isHittable)
    }
    @MainActor
    func testMockStartStopDeliveryAndNavigationNeverClaimsNetwork() throws {
        let app = open("success")
        expect(app, "Mock idle")
        XCTAssertTrue(app.staticTexts["streaming.disclaimer"].label.contains("no network"))
        tap(app, "streaming.start")
        expect(app, "Mock streaming — no network")
        XCTAssertFalse(app.buttons["streaming.start"].isEnabled)
        expectation(for: NSPredicate(format: "NOT label CONTAINS %@", "mock: 0."), evaluatedWith: app.staticTexts["streaming.counts"])
        waitForExpectations(timeout: 8)
        reveal(app, app.buttons["streaming.stop"])
        try app.performAccessibilityAudit()
        app.buttons["streaming.stop"].tap(); expect(app, "Mock idle")
        tap(app, "streaming.start"); expect(app, "Mock streaming — no network")
        tap(app, "streaming.back")
        app.buttons["camera.streaming"].tap(); expect(app, "Mock idle")
        tap(app, "streaming.back"); app.buttons["camera.close"].tap()
        tap(app, "opening.startCamera"); app.buttons["camera.streaming"].tap()
        expect(app, "Mock idle")
    }
    @MainActor
    func testMockFailureAndExplicitRetry() throws {
        let app = open("retry")
        tap(app, "streaming.start"); expect(app, "Mock failed")
        XCTAssertTrue(app.staticTexts["streaming.error"].exists)
        tap(app, "streaming.retry"); expect(app, "Mock streaming — no network")
        tap(app, "streaming.stop"); expect(app, "Mock idle")
    }
    @MainActor
    func testMockBackgroundStopsAndNeverResumesAutomatically() throws {
        let app = open("success")
        tap(app, "streaming.start"); expect(app, "Mock streaming — no network")
        XCUIDevice.shared.press(.home)
        app.activate()
        XCTAssertTrue(app.staticTexts["streaming.status"].waitForExistence(timeout: 8))
        expect(app, "Mock idle")
        XCTAssertTrue(app.buttons["streaming.start"].isEnabled)
    }
    @MainActor
    func testLargestTextMockControlsAndAccessibility() throws {
        let app = open("success", large: true)
        tap(app, "streaming.start"); expect(app, "Mock streaming — no network")
        reveal(app, app.buttons["streaming.stop"])
        XCTAssertGreaterThanOrEqual(app.buttons["streaming.stop"].frame.height, 44)
        XCTAssertTrue(app.buttons["streaming.back"].isHittable)
        try app.performAccessibilityAudit()
        app.buttons["streaming.stop"].tap(); expect(app, "Mock idle")
        tap(app, "streaming.back")
    }
}
