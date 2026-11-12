import XCTest

final class OpeningScreenUITests: XCTestCase {

    @MainActor
    func testVoicePermissionIsExplicitAndDoesNotStartAfterGrant() throws {
        let app = openVoice(mode: "permission")
        XCTAssertEqual(app.staticTexts["voice.status"].label, "Microphone permission needed")
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
        XCTAssertFalse(app.buttons["voice.record"].isEnabled)
        app.buttons["voice.permission"].tap()
        expectVoice(app, "Ready to record")
        XCTAssertTrue(app.buttons["voice.record"].isEnabled)
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
        XCTAssertEqual(app.alerts.count, 0)
        try app.performAccessibilityAudit()
    }

    @MainActor
    func testVoiceDeniedAndRestrictedGuidance() throws {
        for mode in ["denied", "restricted"] {
            let app = openVoice(mode: mode)
            expectVoice(app, mode == "denied" ? "Microphone access denied" : "Microphone access restricted")
            XCTAssertEqual(app.buttons["voice.settings"].exists, mode == "denied")
            XCTAssertFalse(app.buttons["voice.record"].isEnabled)
            XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
            try app.performAccessibilityAudit()
            app.buttons["voice.back"].tap()
            app.terminate()
        }
    }

    @MainActor
    func testVoiceRecordStopAgainCancelAndNavigationCleanup() throws {
        let app = openVoice(mode: "ready")
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
        XCTAssertFalse(app.buttons["voice.stop"].isEnabled)
        XCTAssertFalse(app.buttons["voice.cancel"].isEnabled)
        XCTAssertEqual(app.buttons["voice.record"].label, "Record")
        XCTAssertGreaterThanOrEqual(app.buttons["voice.record"].frame.height, 44)
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        XCTAssertTrue(app.staticTexts["voice.indicator"].exists)
        XCTAssertTrue(app.staticTexts["voice.duration"].label.contains("Remaining:"))
        XCTAssertFalse(app.buttons["voice.record"].isEnabled)
        try app.performAccessibilityAudit()
        app.buttons["voice.stop"].tap()
        expectVoice(app, "Recording stopped")
        XCTAssertEqual(app.buttons["voice.record"].label, "Record Again")
        XCTAssertTrue(app.staticTexts["voice.message"].label.contains("No audio has been uploaded"))
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        app.buttons["voice.cancel"].tap()
        expectVoice(app, "Ready to record")
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        app.buttons["voice.back"].tap()
        app.buttons["opening.voice"].tap()
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
    }

    @MainActor
    func testVoiceInterruptionAndSessionFailure() throws {
        for mode in ["interrupted", "failure"] {
            let app = openVoice(mode: mode)
            app.buttons["voice.record"].tap()
            expectVoice(app, mode == "interrupted" ? "Recording interrupted" : "Recording unavailable")
            XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
            XCTAssertTrue(app.staticTexts["voice.message"].exists)
            try app.performAccessibilityAudit()
            app.terminate()
        }
    }

    @MainActor
    func testVoiceBackgroundDiscardsRecording() throws {
        let app = openVoice(mode: "ready")
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        XCUIDevice.shared.press(.home)
        app.activate()
        expectVoice(app, "Recording interrupted")
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
    }

    @MainActor
    func testVoiceLargestTextAccessibility() throws {
        let app = openVoice(mode: "ready", large: true)
        try app.performAccessibilityAudit()
        XCTAssertTrue(app.buttons["voice.back"].isHittable)
        let record = app.buttons["voice.record"]
        for _ in 0..<10 where !record.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(record.isHittable)
        XCTAssertGreaterThanOrEqual(record.frame.height, 44)
        record.tap()
        let stop = app.buttons["voice.stop"]
        for _ in 0..<10 where !stop.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(stop.isHittable)
        stop.tap()
        app.buttons["voice.back"].tap()
    }

    @MainActor
    private func expectVoice(_ app: XCUIApplication, _ title: String) {
        expectation(for: NSPredicate(format: "label == %@", title), evaluatedWith: app.staticTexts["voice.status"])
        waitForExpectations(timeout: 8)
    }

    @MainActor
    private func openVoice(mode: String, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--voice-test", mode, "--server-test", "success"]
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        let voice = app.buttons["opening.voice"]
        XCTAssertTrue(voice.waitForExistence(timeout: 10))
        for _ in 0..<10 where !voice.isHittable { app.scrollViews.firstMatch.swipeUp() }
        voice.tap()
        XCTAssertTrue(app.buttons["voice.back"].waitForExistence(timeout: 5))
        return app
    }

    @MainActor
    func testServerSettingsSaveHealthInvalidAndClear() throws {
        let app = openServerSettings(mode: "success")
        XCTAssertFalse(app.buttons["server.test"].isEnabled)
        let field = app.descendants(matching: .any).matching(identifier: "server.url").firstMatch
        XCTAssertEqual(field.label, "Backend URL")
        field.tap(); field.typeText("https://backend.example/")
        app.buttons["server.save"].tap()
        XCTAssertTrue(app.staticTexts["server.configuration"].label.contains("https://backend.example"))
        app.buttons["server.test"].tap()
        expectation(for: NSPredicate(format: "label CONTAINS %@", "Server Reachable"), evaluatedWith: app.staticTexts["server.result"])
        waitForExpectations(timeout: 8)
        try app.performAccessibilityAudit()
        app.buttons["server.clear"].tap()
        XCTAssertEqual(app.staticTexts["server.configuration"].label, "Unconfigured")
        XCTAssertFalse(app.buttons["server.test"].isEnabled)
        field.tap(); field.typeText("http://bad.example")
        app.buttons["server.save"].tap()
        XCTAssertTrue(app.staticTexts["server.error"].exists)
        try app.performAccessibilityAudit()
        app.buttons["server.back"].tap()
        XCTAssertTrue(app.buttons["opening.startCamera"].waitForExistence(timeout: 3))
    }

    @MainActor
    func testServerSettingsFailureAndCancellation() throws {
        for mode in ["error", "loading"] {
            let app = openServerSettings(mode: mode)
            app.descendants(matching: .any).matching(identifier: "server.url").firstMatch.tap()
            app.descendants(matching: .any).matching(identifier: "server.url").firstMatch.typeText("https://backend.example")
            app.buttons["server.save"].tap()
            app.buttons["server.test"].tap()
            if mode == "loading" {
                XCTAssertTrue(app.buttons["server.cancel"].waitForExistence(timeout: 5))
                XCTAssertFalse(app.buttons["server.test"].isEnabled)
                try app.performAccessibilityAudit()
                app.buttons["server.cancel"].tap()
                XCTAssertEqual(app.staticTexts["server.result"].label, "Connection test cancelled.")
                XCTAssertTrue(app.buttons["server.test"].isEnabled)
            } else {
                expectation(for: NSPredicate(format: "label CONTAINS %@", "HTTP error"), evaluatedWith: app.staticTexts["server.result"])
                waitForExpectations(timeout: 8)
                try app.performAccessibilityAudit()
            }
            app.terminate()
        }
    }

    @MainActor
    func testServerSettingsLargestTextAndQuestionNavigation() throws {
        let app = openServerSettings(mode: "success", large: true)
        try app.performAccessibilityAudit()
        XCTAssertTrue(app.buttons["server.back"].isHittable)
        app.buttons["server.back"].tap()
        let start = app.buttons["opening.startCamera"]
        for _ in 0..<5 where !start.isHittable { app.scrollViews.firstMatch.swipeUp() }
        start.tap()
        app.buttons["camera.question"].tap()
        let settings = app.buttons["question.settings"]
        for _ in 0..<8 where !settings.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(settings.isHittable)
        XCTAssertTrue(app.staticTexts["question.connection"].label.contains("Configure a server"))
        settings.tap()
        XCTAssertTrue(app.buttons["server.back"].waitForExistence(timeout: 5))
        app.buttons["server.back"].tap()
        app.buttons["question.close"].tap()
        XCTAssertTrue(app.buttons["camera.close"].waitForExistence(timeout: 5))
    }

    @MainActor
    private func openServerSettings(mode: String, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--server-test", mode]
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        let settings = app.buttons["opening.settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 10))
        for _ in 0..<8 where !settings.isHittable { app.scrollViews.firstMatch.swipeUp() }
        settings.tap()
        XCTAssertTrue(app.buttons["server.save"].waitForExistence(timeout: 5))
        return app
    }

    @MainActor
    func testSnapshotQuestionMockSuccessRequiresExplicitAsk() throws {
        let app = launchQuestion(scenario: "success")
        XCTAssertFalse(app.staticTexts["question.answer"].exists)
        app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.tap()
        app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.typeText("What is visible?")
        XCTAssertFalse(app.staticTexts["question.answer"].exists)
        app.buttons["question.ask"].tap()
        XCTAssertTrue(app.staticTexts["question.answer"].waitForExistence(timeout: 8))
        XCTAssertEqual(app.staticTexts["question.answer"].label, "Mock answer: a red test square.")
        XCTAssertEqual(app.staticTexts["question.model"].label, "Model: mock-vision")
        try app.performAccessibilityAudit()
        app.buttons["question.close"].tap()
        XCTAssertTrue(app.buttons["camera.close"].waitForExistence(timeout: 3))
    }

    @MainActor
    func testSnapshotQuestionMockErrorAndCancel() throws {
        for scenario in ["error", "loading"] {
            let app = launchQuestion(scenario: scenario)
            app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.tap()
            app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.typeText("What is visible?")
            app.buttons["question.ask"].tap()
            if scenario == "error" {
                XCTAssertTrue(app.staticTexts["question.error"].waitForExistence(timeout: 8))
                XCTAssertTrue(app.staticTexts["question.error"].label.contains("503"))
                XCTAssertFalse(app.staticTexts["question.answer"].exists)
                try app.performAccessibilityAudit()
            } else {
                XCTAssertTrue(app.buttons["question.cancel"].waitForExistence(timeout: 5))
                XCTAssertFalse(app.buttons["question.ask"].isEnabled)
                try app.performAccessibilityAudit()
                app.buttons["question.cancel"].tap()
                XCTAssertTrue(app.buttons["question.ask"].isEnabled)
                XCTAssertFalse(app.staticTexts["question.answer"].exists)
            }
            app.terminate()
        }
    }

    @MainActor
    func testSnapshotWithoutCameraShowsMissingFrame() throws {
        let app = launchQuestion(scenario: nil)
        app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.tap()
        app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.typeText("What is visible?")
        app.buttons["question.ask"].tap()
        XCTAssertTrue(app.staticTexts["question.error"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.staticTexts["question.error"].label.contains("No camera frame"))
        XCTAssertFalse(app.staticTexts["question.answer"].exists)
    }

    @MainActor
    func testSnapshotLargestTextAccessibility() throws {
        let app = launchQuestion(scenario: "success", large: true)
        try app.performAccessibilityAudit()
        XCTAssertTrue(app.buttons["question.close"].isHittable)
        app.buttons["question.close"].tap()
    }

    @MainActor
    private func launchQuestion(scenario: String?, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        if let scenario { app.launchArguments += ["--snapshot-test", scenario] }
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        let start = app.buttons["opening.startCamera"]
        XCTAssertTrue(start.waitForExistence(timeout: 10))
        for _ in 0..<5 where !start.isHittable { app.scrollViews.firstMatch.swipeUp() }
        start.tap()
        XCTAssertTrue(app.buttons["camera.question"].waitForExistence(timeout: 5))
        app.buttons["camera.question"].tap()
        XCTAssertTrue(app.buttons["question.close"].waitForExistence(timeout: 5))
        return app
    }

    @MainActor
    func testOpeningScreenAndSimulatorCameraNavigation() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        XCTAssertTrue(app.staticTexts["opening.title"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["opening.title"].label, "WorldOutLoud")
        XCTAssertEqual(app.staticTexts["opening.subtitle"].label, "AI Visual Assistant")
        XCTAssertTrue(app.staticTexts["opening.cameraStatus"].exists)
        let camera = app.buttons["opening.startCamera"]
        XCTAssertTrue(camera.isHittable)
        XCTAssertGreaterThanOrEqual(camera.frame.height, 44)
        try app.performAccessibilityAudit()
        attachScreenshot(app, name: "Opening screen")
        camera.tap()
        assertStatus(app, "Camera unavailable in Simulator")
        XCTAssertTrue(app.staticTexts["camera.privacy"].exists)
        XCTAssertFalse(app.buttons["camera.settings"].exists)
        XCTAssertFalse(app.buttons["camera.retry"].exists)
        XCTAssertEqual(app.alerts.count, 0)
        try app.performAccessibilityAudit()
        attachScreenshot(app, name: "Simulator camera limitation")
        app.buttons["camera.close"].tap()
        XCTAssertTrue(camera.waitForExistence(timeout: 3))
        camera.tap()
        assertStatus(app, "Camera unavailable in Simulator")
        XCUIDevice.shared.press(.home)
        app.activate()
        assertStatus(app, "Camera unavailable in Simulator")
        app.buttons["camera.close"].tap()
    }

    @MainActor
    func testLargestAccessibilityTextKeepsCameraReachable() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += [
            "-UIPreferredContentSizeCategoryName",
            "UICTContentSizeCategoryAccessibilityXXXL"
        ]
        app.launch()
        XCTAssertTrue(app.staticTexts["opening.title"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["opening.title"].label, "WorldOutLoud")
        attachScreenshot(app, name: "Largest accessibility text top")
        let camera = app.buttons["opening.startCamera"]
        for _ in 0..<5 where !camera.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(camera.isHittable)
        XCTAssertGreaterThanOrEqual(camera.frame.height, 44)
        try app.performAccessibilityAudit()
        camera.tap()
        assertStatus(app, "Camera unavailable in Simulator")
        XCTAssertTrue(app.buttons["camera.close"].isHittable)
        try app.performAccessibilityAudit()
        attachScreenshot(app, name: "Largest accessibility camera text")
        app.buttons["camera.close"].tap()
    }

    @MainActor
    func testSimulatedDeniedAndRestrictedCameraScreens() throws {
        for (state, title) in [("denied", "Camera access denied"), ("restricted", "Camera access restricted")] {
            let app = launchCamera(state: state)
            assertStatus(app, title)
            XCTAssertEqual(app.buttons["camera.settings"].exists, state == "denied")
            XCTAssertFalse(app.buttons["camera.retry"].exists)
            try app.performAccessibilityAudit()
            attachScreenshot(app, name: "Simulated \(state)")
            app.buttons["camera.close"].tap()
            XCTAssertTrue(app.buttons["opening.startCamera"].waitForExistence(timeout: 3))
            app.terminate()
        }
    }

    @MainActor
    func testSimulatedUnavailableFailureAndInterruptionCanRetry() throws {
        for (state, title) in [("unavailable", "Camera unavailable"),
                               ("failed", "Camera could not start"),
                               ("interrupted", "Camera interrupted")] {
            let app = launchCamera(state: state)
            assertStatus(app, title)
            XCTAssertTrue(app.buttons["camera.retry"].isHittable)
            XCTAssertFalse(app.buttons["camera.settings"].exists)
            app.buttons["camera.retry"].tap()
            assertStatus(app, title)
            try app.performAccessibilityAudit()
            app.buttons["camera.close"].tap()
            app.terminate()
        }
    }

    @MainActor
    private func launchCamera(state: String) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        // Debug Simulator-only presentation seam; no real permission or device
        // availability is changed, and no fake preview is offered.
        app.launchArguments += ["--camera-test-state", state]
        app.launch()
        XCTAssertTrue(app.buttons["opening.startCamera"].waitForExistence(timeout: 10))
        app.buttons["opening.startCamera"].tap()
        return app
    }

    @MainActor
    private func assertStatus(_ app: XCUIApplication, _ title: String) {
        XCTAssertTrue(app.staticTexts["camera.status"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["camera.status"].label, title)
    }

    @MainActor
    private func attachScreenshot(_ app: XCUIApplication, name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
