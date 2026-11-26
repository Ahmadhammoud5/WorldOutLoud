import XCTest

extension XCUIApplication {
    /// The app opens on the Live shell (Home, Voice, Memory, Help, Settings). The earlier development tools tested in
    /// this file are under Settings › Developer tools › Other tools.
    @MainActor func launchToDeveloperTools() {
        launch()
        let settings = tabBars.buttons["Settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 10))
        settings.tap()
        let tools = buttons["settings.developerTools"]
        // Developer tools is the last Settings section (a long form at the largest text sizes).
        for _ in 0..<40 where !(tools.exists && tools.isHittable) { swipeUp(velocity: .fast) }
        XCTAssertTrue(tools.exists)
        tools.tap()
        XCTAssertTrue(buttons["opening.close"].waitForExistence(timeout: 5))
    }
}

final class OpeningScreenUITests: XCTestCase {

    @MainActor
    func testOceanHelpAndQuickActions() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--voice-test", "ready", "--server-test", "success"]
        app.launchToDeveloperTools()
        XCTAssertTrue(app.buttons["opening.help"].waitForExistence(timeout: 10))
        app.buttons["opening.help"].tap()
        XCTAssertTrue(app.buttons["opening.helpDone"].waitForExistence(timeout: 5))
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Ocean Help")
        app.buttons["opening.helpDone"].tap()
        XCTAssertTrue(app.buttons["opening.helpDone"].waitForNonExistence(timeout: 5))
        let home = app.scrollViews["opening.content"]
        XCTAssertTrue(home.exists)
        home.swipeUp()
        tapAssistant(app, "opening.quickVoice")
        XCTAssertTrue(app.buttons["voice.back"].waitForExistence(timeout: 5))
        expectVoice(app, "Ready to record")
        app.buttons["voice.back"].tap()
        home.swipeUp()
        tapAssistant(app, "opening.quickSettings")
        XCTAssertTrue(app.buttons["server.save"].waitForExistence(timeout: 5))
        app.buttons["server.back"].tap()
        XCTAssertTrue(app.buttons["opening.startCamera"].exists)
    }


    @MainActor
    func testPremiumLargestTextSaveTarget() throws {
        let app = openServerSettings(mode: "success", large: true)
        let field = app.descendants(matching: .any).matching(identifier: "server.url").firstMatch
        scrollAssistant(app, to: field)
        field.tap()
        field.typeText("https://backend.example")
        scrollAssistant(app, to: app.buttons["server.save"])
        attachScreenshot(app, name: "Largest text before Save")
        let before = XCTAttachment(string: app.debugDescription)
        before.name = "Largest text Save hierarchy"; before.lifetime = .keepAlways; add(before)
        app.buttons["server.save"].tap()
        attachScreenshot(app, name: "Largest text after Save")
        XCTAssertTrue(app.buttons["server.back"].exists)
        XCTAssertTrue(app.staticTexts["server.configuration"].label.contains("https://backend.example"))
    }

    @MainActor
    func testPremiumLightAppearance() throws {
        try auditPremiumAppearance("Light")
    }

    @MainActor
    func testPremiumDarkAppearance() throws {
        try auditPremiumAppearance("Dark")
    }

    @MainActor
    private func auditPremiumAppearance(_ appearance: String) throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        let originalAppearance = XCUIDevice.shared.appearance
        defer { XCUIDevice.shared.appearance = originalAppearance }
        XCUIDevice.shared.appearance = appearance == "Dark" ? .dark : .light
        app.launchArguments += ["--voice-test", "ready", "--snapshot-test", "success",
                                "--server-test", "success"]
        app.launchToDeveloperTools()
        XCUIDevice.shared.appearance = appearance == "Dark" ? .dark : .light
        XCTAssertEqual(XCUIDevice.shared.appearance, appearance == "Dark" ? .dark : .light)
        XCTAssertTrue(app.buttons["opening.startCamera"].waitForExistence(timeout: 10))
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Premium \(appearance) Home")
        app.buttons["opening.startCamera"].tap()
        XCTAssertTrue(app.buttons["camera.question"].waitForExistence(timeout: 5))
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Premium \(appearance) Camera fallback")
        app.buttons["camera.question"].tap()
        XCTAssertTrue(app.staticTexts["voice.status"].waitForExistence(timeout: 5))
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Premium \(appearance) Voice idle")
        let record = app.buttons["voice.record"]
        for _ in 0..<12 where !record.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(record.isHittable)
        XCTAssertGreaterThanOrEqual(record.frame.height, 44)
        record.tap()
        expectVoice(app, "Recording")
        let stop = app.buttons["voice.stop"]
        for _ in 0..<12 where !stop.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(stop.isHittable)
        stop.tap()
        expectVoice(app, "Recording stopped")
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Premium \(appearance) Voice stopped")
    }

    @MainActor
    func testOfflineSpeechDiagnosticLanguagesNeverAutoplayOrExposeSend() throws {
        continueAfterFailure = false
        for language in ["en", "fr", "ar"] {
            let app = XCUIApplication()
            app.launchArguments += ["--tts-diagnostics", language, "--speech-test"]
            app.launchToDeveloperTools()
            tapAssistant(app, "opening.speechDiagnostic")
            XCTAssertTrue(app.staticTexts["speech.diagnostic"].waitForExistence(timeout: 5))
            XCTAssertTrue(app.staticTexts["assistant.answer"].exists)
            XCTAssertFalse(app.buttons["assistant.send"].exists)
            tapAssistant(app, "speech.speak")
            XCTAssertTrue(app.buttons["speech.stop"].isEnabled)
            tapAssistant(app, "speech.replay")
            tapAssistant(app, "speech.stop")
            XCTAssertTrue(app.buttons["speech.speak"].isEnabled)
            tapAssistant(app, "assistant.dismiss")
            XCTAssertFalse(app.buttons["speech.stop"].exists)
            app.terminate()
        }
    }
    @MainActor
    func testOfflineSpeechDiagnosticLargestTextAndBackgroundCleanup() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--tts-diagnostics", "fr", "--speech-test",
            "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launchToDeveloperTools()
        tapAssistant(app, "opening.speechDiagnostic")
        tapAssistant(app, "speech.speak")
        scrollAssistant(app, to: app.buttons["speech.stop"])
        XCTAssertGreaterThanOrEqual(app.buttons["speech.stop"].frame.height, 44)
        try app.settledAccessibilityAudit()
        XCUIDevice.shared.press(.home)
        app.activate()
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        XCTAssertFalse(app.buttons["speech.stop"].exists)
        // Foregrounding and answer cleanup can finish on separate UI turns.
        expectation(for: NSPredicate(format: "hittable == true"), evaluatedWith: app.buttons["voice.back"])
        waitForExpectations(timeout: 5)
        if !app.buttons["voice.back"].isHittable {
            let screenshot = XCTAttachment(screenshot: app.screenshot()); screenshot.lifetime = .keepAlways; add(screenshot)
        }
        XCTAssertTrue(app.buttons["voice.back"].isHittable)
    }
    @MainActor
    func testAnswerSpeechExplicitSpeakStopReplayAndDismiss() throws {
        let app = openAssistant(mode: "success")
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        scrollAssistant(app, to: app.buttons["speech.speak"])
        XCTAssertTrue(app.buttons["speech.speak"].isEnabled)
        XCTAssertFalse(app.buttons["speech.stop"].isEnabled)
        tapAssistant(app, "speech.speak")
        XCTAssertFalse(app.buttons["speech.speak"].isEnabled)
        XCTAssertTrue(app.buttons["speech.stop"].isEnabled)
        tapAssistant(app, "speech.replay")
        XCTAssertTrue(app.buttons["speech.stop"].isEnabled)
        tapAssistant(app, "speech.stop")
        XCTAssertTrue(app.buttons["speech.speak"].isEnabled)
        tapAssistant(app, "speech.replay")
        tapAssistant(app, "assistant.dismiss")
        XCTAssertFalse(app.buttons["speech.stop"].exists)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        scrollAssistant(app, to: app.buttons["speech.stop"])
        XCTAssertFalse(app.buttons["speech.stop"].isEnabled)
    }

    @MainActor
    func testAnswerSpeechLargestTextAndRecordAgain() throws {
        let app = openAssistant(mode: "success", large: true)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        tapAssistant(app, "speech.speak")
        for id in ["speech.stop", "speech.replay"] {
            scrollAssistant(app, to: app.buttons[id])
            XCTAssertGreaterThanOrEqual(app.buttons[id].frame.height, 44)
        }
        tapAssistant(app, "voice.record")
        expectVoice(app, "Recording")
        XCTAssertFalse(app.buttons["speech.stop"].exists)
    }

    @MainActor
    func testAssistantExplicitSendShowsQuestionAnswerAndCanAskAgain() throws {
        let app = openAssistant(mode: "success")
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        XCTAssertFalse(app.staticTexts["assistant.question"].exists)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        XCTAssertEqual(app.staticTexts["assistant.question"].label, "What is in this test snapshot?")
        XCTAssertEqual(app.staticTexts["assistant.answer"].label, "Mock AI answer: a red test square.")
        scrollAssistant(app, to: app.buttons["speech.language"])
        try app.settledAccessibilityAudit()
        scrollAssistant(app, to: app.buttons["assistant.dismiss"])
        try app.settledAccessibilityAudit()
        app.buttons["assistant.dismiss"].tap()
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        tapAssistant(app, "assistant.again")
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.buttons["assistant.send"].exists)
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
    }

    @MainActor
    func testAssistantFailureRetriesWithoutRecordingAgain() throws {
        let app = openAssistant(mode: "retry")
        let duration = app.staticTexts["voice.duration"].label
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.error"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["assistant.error"].label.contains("503"))
        expectVoice(app, "Recording stopped")
        XCTAssertEqual(app.staticTexts["voice.duration"].label, duration)
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("held in memory"))
        scrollAssistant(app, to: app.staticTexts["assistant.error"])
        try app.settledAccessibilityAudit()
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
    }

    @MainActor
    func testAssistantLoadingCancellationAndDelete() throws {
        let app = openAssistant(mode: "loading")
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.buttons["assistant.cancel"].waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["assistant.send"].isEnabled)
        XCTAssertFalse(app.buttons["voice.record"].isEnabled)
        scrollAssistant(app, to: app.buttons["assistant.cancel"])
        try app.settledAccessibilityAudit()
        app.buttons["assistant.cancel"].tap()
        XCTAssertTrue(app.buttons["assistant.send"].isEnabled)
        expectVoice(app, "Recording stopped")
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.buttons["assistant.cancel"].waitForExistence(timeout: 8))
        tapAssistant(app, "voice.cancel")
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.buttons["assistant.send"].exists)
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        app.buttons["voice.back"].tap()
        app.buttons["camera.question"].tap()
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
    }

    @MainActor
    func testAssistantMissingConfigurationOffersSettings() throws {
        let app = openAssistant(mode: "success", configured: false)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.error"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["assistant.error"].label.contains("Server not configured"))
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        scrollAssistant(app, to: app.buttons["assistant.settings"])
        captureVoiceAuditEvidence(app, name: "Missing server - original audit position", textSize: "default")
        try app.settledAccessibilityAudit()
        app.buttons["assistant.settings"].tap()
        XCTAssertTrue(app.buttons["server.save"].waitForExistence(timeout: 5))
        app.buttons["server.back"].tap()
        expectVoice(app, "Ready to record")
    }

    @MainActor
    func testAssistantMissingConfigurationMockTextWhenFullyVisible() throws {
        let app = openAssistant(mode: "success", configured: false)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.error"].waitForExistence(timeout: 8))
        scrollAssistant(app, to: app.buttons["assistant.settings"])
        captureVoiceAuditEvidence(app, name: "Control - before ordinary scrolling", textSize: "default")

        let viewport = app.scrollViews["voice.controls"]
        XCTAssertTrue(viewport.exists)
        let description = app.staticTexts["Simulator mock controls. No microphone or audio file is used."]
        let title = viewport.staticTexts["Voice Question"]
        let headerBefore = app.buttons["voice.back"].frame
        let textBefore = description.frame
        let snapshotBefore = app.staticTexts["voice.snapshot"].frame
        let originalLabel = description.label

        // Ordinary scrolling only. No view, accessibility attribute, color,
        // audit scope or assertion in the original failing test is changed.
        for _ in 0..<12 {
            if viewport.frame.contains(description.frame) && title.isHittable { break }
            viewport.swipeDown()
        }
        XCTAssertTrue(viewport.frame.contains(description.frame))
        XCTAssertTrue(description.isHittable)
        XCTAssertEqual(description.label, originalLabel)
        XCTAssertEqual(app.buttons["voice.back"].frame.minY, headerBefore.minY, accuracy: 1)
        XCTAssertEqual(description.frame.minY - textBefore.minY,
                       app.staticTexts["voice.snapshot"].frame.minY - snapshotBefore.minY, accuracy: 1)
        captureVoiceAuditEvidence(app, name: "Control - same text fully visible", textSize: "default")
        try app.settledAccessibilityAudit()
        XCTAssertTrue(app.staticTexts["assistant.error"].exists)
        XCTAssertTrue(app.buttons["assistant.settings"].exists)
    }

    @MainActor
    private func captureVoiceAuditEvidence(_ app: XCUIApplication, name: String, textSize: String) {
        #if targetEnvironment(simulator)
        // These launch scenarios use synthetic snapshots/audio and fixed text.
        // Never collect physical camera/user media through this diagnostic.
        let viewport = app.scrollViews.containing(.button, identifier: "voice.record").firstMatch
        let description = app.staticTexts["Simulator mock controls. No microphone or audio file is used."]
        guard viewport.exists, description.exists else { XCTFail("Voice evidence elements missing"); return }
        func rect(_ frame: CGRect) -> [String: Double] {
            ["x": frame.minX, "y": frame.minY, "width": frame.width, "height": frame.height]
        }
        let intersection = description.frame.intersection(viewport.frame)
        let evidence: [String: Any] = [
            "launchTextSize": textSize,
            "window": rect(app.frame), "scrollViewport": rect(viewport.frame),
            "fixedBackHeader": rect(app.buttons["voice.back"].frame),
            "description": rect(description.frame), "descriptionLabel": description.label,
            "descriptionIsHittable": description.isHittable,
            "descriptionFullyInViewport": viewport.frame.contains(description.frame),
            "visibleIntersection": intersection.isNull ? NSNull() : rect(intersection),
        ]
        if let data = try? JSONSerialization.data(withJSONObject: evidence, options: [.prettyPrinted, .sortedKeys]),
           let json = String(data: data, encoding: .utf8) {
            let geometry = XCTAttachment(string: json)
            geometry.name = name + " - geometry.json"; geometry.lifetime = .keepAlways; add(geometry)
        }
        let hierarchy = XCTAttachment(string: app.debugDescription)
        hierarchy.name = name + " - hierarchy"; hierarchy.lifetime = .keepAlways; add(hierarchy)
        attachScreenshot(app, name: name)
        #endif
    }

    @MainActor
    func testAssistantServerChangeCancelsAndClearsResult() throws {
        let app = openAssistant(mode: "loading")
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.buttons["assistant.cancel"].waitForExistence(timeout: 8))
        tapAssistant(app, "assistant.settings")
        app.buttons["server.clear"].tap()
        let field = app.descendants(matching: .any).matching(identifier: "server.url").firstMatch
        field.tap(); field.typeText("https://other.example")
        app.buttons["server.save"].tap(); app.buttons["server.back"].tap()
        expectVoice(app, "Ready to record")
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        XCTAssertFalse(app.buttons["assistant.send"].exists)
    }

    @MainActor
    func testAssistantLargestTextAnswerAndControls() throws {
        let app = openAssistant(mode: "success", large: true)
        tapAssistant(app, "assistant.send")
        XCTAssertTrue(app.staticTexts["assistant.answer"].waitForExistence(timeout: 8))
        scrollAssistant(app, to: app.buttons["assistant.dismiss"])
        try app.settledAccessibilityAudit()
        XCTAssertTrue(app.buttons["voice.back"].isHittable)
        XCTAssertGreaterThanOrEqual(app.buttons["assistant.dismiss"].frame.height, 44)
        app.buttons["assistant.dismiss"].tap()
    }

    @MainActor
    private func scrollAssistant(_ app: XCUIApplication, to element: XCUIElement) {
        // isHittable ignores the opaque bottom dock (a safe-area inset); real taps there hit the dock.
        let dock = app.descendants(matching: .any)["opening.home"]
        // Home stays in the hierarchy under pushed screens; only an on-screen (hittable) dock can cover a target.
        // A target that is itself in the dock row is not covered by the dock.
        func inDock() -> Bool { abs(element.frame.minY - dock.frame.minY) < 12 }
        func behindDock() -> Bool { dock.exists && dock.isHittable && element.exists && !inDock() && element.frame.maxY > dock.frame.minY - 18 }
        for _ in 0..<14 where !element.isHittable || behindDock() {
            if element.exists && element.frame.minY < app.frame.midY { app.scrollViews.firstMatch.swipeDown() }
            else { app.scrollViews.firstMatch.swipeUp() }
        }
        XCTAssertTrue(element.isHittable)
        XCTAssertFalse(behindDock())
    }
    @MainActor
    private func tapAssistant(_ app: XCUIApplication, _ id: String) {
        let button = app.buttons[id]; scrollAssistant(app, to: button); button.tap()
    }
    @MainActor
    private func openAssistant(mode: String, configured: Bool = true, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--voice-test", "ready", "--snapshot-test", "success", "--server-test", "success", "--assistant-test", mode, "--speech-test"]
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchToDeveloperTools()
        if configured {
            tapAssistant(app, "opening.settings")
            let field = app.descendants(matching: .any).matching(identifier: "server.url").firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            scrollAssistant(app, to: field); field.tap(); field.typeText("https://backend.example")
            tapAssistant(app, "server.save"); app.buttons["server.back"].tap()
        }
        tapAssistant(app, "opening.startCamera")
        app.buttons["camera.question"].tap()
        XCTAssertTrue(app.buttons["voice.back"].waitForExistence(timeout: 5))
        tapAssistant(app, "voice.record"); expectVoice(app, "Recording")
        tapAssistant(app, "voice.stop"); expectVoice(app, "Recording stopped")
        XCTAssertFalse(app.staticTexts["assistant.answer"].exists)
        return app
    }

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
        try app.settledAccessibilityAudit()
    }

    @MainActor
    func testVoiceDeniedAndRestrictedGuidance() throws {
        for mode in ["denied", "restricted"] {
            let app = openVoice(mode: mode)
            expectVoice(app, mode == "denied" ? "Microphone access denied" : "Microphone access restricted")
            XCTAssertEqual(app.buttons["voice.settings"].exists, mode == "denied")
            XCTAssertFalse(app.buttons["voice.record"].isEnabled)
            XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
            try app.settledAccessibilityAudit()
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
        try app.settledAccessibilityAudit()
        app.buttons["voice.stop"].tap()
        expectVoice(app, "Recording stopped")
        XCTAssertEqual(app.buttons["voice.record"].label, "Record Again")
        XCTAssertFalse(app.buttons["voice.stop"].isEnabled)
        XCTAssertFalse(app.buttons["assistant.send"].exists)
        XCTAssertFalse(app.staticTexts["voice.snapshot"].exists)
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
            try app.settledAccessibilityAudit()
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
        captureVoiceAuditEvidence(app, name: "Voice maximum Dynamic Type", textSize: "UICTContentSizeCategoryAccessibilityXXXL")
        try app.settledAccessibilityAudit()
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
        app.launchToDeveloperTools()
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
        try app.settledAccessibilityAudit()
        app.buttons["server.clear"].tap()
        XCTAssertEqual(app.staticTexts["server.configuration"].label, "Unconfigured")
        XCTAssertFalse(app.buttons["server.test"].isEnabled)
        field.tap(); field.typeText("http://bad.example")
        app.buttons["server.save"].tap()
        XCTAssertTrue(app.staticTexts["server.error"].exists)
        try app.settledAccessibilityAudit()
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
                try app.settledAccessibilityAudit()
                app.buttons["server.cancel"].tap()
                XCTAssertEqual(app.staticTexts["server.result"].label, "Connection test cancelled.")
                XCTAssertTrue(app.buttons["server.test"].isEnabled)
            } else {
                expectation(for: NSPredicate(format: "label CONTAINS %@", "HTTP error"), evaluatedWith: app.staticTexts["server.result"])
                waitForExpectations(timeout: 8)
                try app.settledAccessibilityAudit()
            }
            app.terminate()
        }
    }

    @MainActor
    func testServerSettingsLargestTextAndQuestionNavigation() throws {
        let app = openServerSettings(mode: "success", large: true)
        try app.settledAccessibilityAudit()
        XCTAssertTrue(app.buttons["server.back"].isHittable)
        app.buttons["server.back"].tap()
        let start = app.buttons["opening.startCamera"]
        for _ in 0..<5 where !start.isHittable { app.scrollViews.firstMatch.swipeUp() }
        start.tap()
        app.buttons["camera.question"].tap()
        XCTAssertTrue(app.staticTexts["voice.status"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.exists)
        XCTAssertTrue(app.buttons["voice.back"].isHittable)
        app.buttons["voice.back"].tap()
        XCTAssertTrue(app.buttons["camera.close"].waitForExistence(timeout: 5))
        app.buttons["camera.close"].tap()
        let settings = app.buttons["opening.settings"]
        for _ in 0..<8 where !settings.isHittable { app.scrollViews.firstMatch.swipeUp() }
        settings.tap()
        XCTAssertTrue(app.buttons["server.back"].waitForExistence(timeout: 5))
    }

    @MainActor
    private func openServerSettings(mode: String, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--server-test", mode]
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchToDeveloperTools()
        let settings = app.buttons["opening.settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 10))
        for _ in 0..<8 where !settings.isHittable { app.scrollViews.firstMatch.swipeUp() }
        settings.tap()
        XCTAssertTrue(app.buttons["server.save"].waitForExistence(timeout: 5))
        return app
    }

    @MainActor
    func testCameraVoiceRequiresRecordAndRetainsOneSnapshot() throws {
        let app = launchCameraVoice()
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "question.input").firstMatch.exists)
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("Record pairs"))
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        XCTAssertTrue(app.staticTexts["voice.indicator"].exists)
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("held in memory"))
        app.buttons["voice.stop"].tap()
        expectVoice(app, "Recording stopped")
        XCTAssertEqual(app.buttons["voice.record"].label, "Record Again")
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("held in memory"))
        try app.settledAccessibilityAudit()
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording")
        app.buttons["voice.cancel"].tap()
        expectVoice(app, "Ready to record")
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("Record pairs"))
        app.buttons["voice.back"].tap()
        XCTAssertTrue(app.buttons["camera.close"].waitForExistence(timeout: 3))
    }

    @MainActor
    func testCameraVoiceErrorAndCancellation() throws {
        for mode in ["failure", "ready"] {
            let app = launchCameraVoice(mode: mode)
            app.buttons["voice.record"].tap()
            if mode == "failure" {
                expectVoice(app, "Recording unavailable")
                XCTAssertTrue(app.staticTexts["voice.message"].label.contains("audio session"))
                XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("Record pairs"))
                try app.settledAccessibilityAudit()
            } else {
                expectVoice(app, "Recording")
                XCTAssertFalse(app.buttons["voice.record"].isEnabled)
                XCTAssertTrue(app.buttons["voice.cancel"].isEnabled)
                try app.settledAccessibilityAudit()
                app.buttons["voice.cancel"].tap()
                expectVoice(app, "Ready to record")
                XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
                XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("Record pairs"))
            }
            app.terminate()
        }
    }

    @MainActor
    func testCameraVoiceWithoutFrameShowsActionableError() throws {
        let app = launchCameraVoice(withFrame: false)
        app.buttons["voice.record"].tap()
        expectVoice(app, "Recording unavailable")
        XCTAssertTrue(app.staticTexts["voice.message"].label.contains("No camera frame"))
        XCTAssertFalse(app.staticTexts["voice.indicator"].exists)
        XCTAssertTrue(app.staticTexts["voice.snapshot"].label.contains("Record pairs"))
        try app.settledAccessibilityAudit()
    }

    @MainActor
    func testCameraVoiceLargestTextAccessibility() throws {
        let app = launchCameraVoice(large: true)
        captureVoiceAuditEvidence(app, name: "Camera voice maximum Dynamic Type", textSize: "UICTContentSizeCategoryAccessibilityXXXL")
        try app.settledAccessibilityAudit()
        XCTAssertTrue(app.buttons["voice.back"].isHittable)
        let record = app.buttons["voice.record"]
        for _ in 0..<10 where !record.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(record.isHittable)
        record.tap()
        let stop = app.buttons["voice.stop"]
        for _ in 0..<10 where !stop.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(stop.isHittable)
        stop.tap()
        app.buttons["voice.back"].tap()
    }

    @MainActor
    private func launchCameraVoice(mode: String = "ready", withFrame: Bool = true, large: Bool = false) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["--voice-test", mode, "--server-test", "success"]
        if withFrame { app.launchArguments += ["--snapshot-test", "success"] }
        if large { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchToDeveloperTools()
        let start = app.buttons["opening.startCamera"]
        XCTAssertTrue(start.waitForExistence(timeout: 10))
        for _ in 0..<5 where !start.isHittable { app.scrollViews.firstMatch.swipeUp() }
        start.tap()
        app.buttons["camera.question"].tap()
        XCTAssertTrue(app.buttons["voice.back"].waitForExistence(timeout: 5))
        return app
    }

    @MainActor
    func testOpeningScreenAndSimulatorCameraNavigation() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchToDeveloperTools()
        XCTAssertTrue(app.staticTexts["opening.title"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["opening.title"].label, "WorldOutLoud")
        XCTAssertEqual(app.staticTexts["opening.subtitle"].label, "AI Visual Assistant")
        XCTAssertTrue(app.staticTexts["opening.cameraStatus"].exists)
        let camera = app.buttons["opening.startCamera"]
        XCTAssertTrue(camera.isHittable)
        XCTAssertGreaterThanOrEqual(camera.frame.height, 44)
        try app.settledAccessibilityAudit()
        attachScreenshot(app, name: "Opening screen")
        camera.tap()
        assertStatus(app, "Camera unavailable in Simulator")
        XCTAssertTrue(app.staticTexts["camera.privacy"].exists)
        XCTAssertFalse(app.buttons["camera.settings"].exists)
        XCTAssertFalse(app.buttons["camera.retry"].exists)
        XCTAssertEqual(app.alerts.count, 0)
        try app.settledAccessibilityAudit()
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
        app.launchToDeveloperTools()
        XCTAssertTrue(app.staticTexts["opening.title"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["opening.title"].label, "WorldOutLoud")
        attachScreenshot(app, name: "Largest accessibility text top")
        let camera = app.buttons["opening.startCamera"]
        for _ in 0..<5 where !camera.isHittable { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(camera.isHittable)
        XCTAssertGreaterThanOrEqual(camera.frame.height, 44)
        try app.settledAccessibilityAudit()
        camera.tap()
        assertStatus(app, "Camera unavailable in Simulator")
        XCTAssertTrue(app.buttons["camera.close"].isHittable)
        try app.settledAccessibilityAudit()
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
            try app.settledAccessibilityAudit()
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
            try app.settledAccessibilityAudit()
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
        app.launchToDeveloperTools()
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

extension XCUIApplication {
    /// Runs the complete, unfiltered audit only after scrolling momentum and
    /// navigation transitions finish, so pixels and element frames match.
    @MainActor
    func settledAccessibilityAudit() throws {
        waitUntilStill()
        // Diagnostic only: every issue is still reported (the handler returns false).
        try performAccessibilityAudit { issue in
            let detail = "\(issue.auditType) \(issue.compactDescription): \(issue.element.map { "\($0.elementType.rawValue) '\($0.label)' id='\($0.identifier)' \($0.frame)" } ?? "no element")"
            XCTContext.runActivity(named: "Audit issue — \(detail)") { _ in }
            return false
        }
    }

    /// Waits until element frames stop changing (scroll deceleration, push transitions).
    /// A tap during deceleration only stops the scroll and never activates the control.
    @MainActor
    func waitUntilStill() {
        var previous: [CGRect] = []
        for _ in 0..<24 {
            let frames = ((try? snapshot())?.children ?? []).flatMap(Self.frames)
            if !frames.isEmpty && frames == previous { return }
            previous = frames
            Thread.sleep(forTimeInterval: 0.25)
        }
    }

    private static func frames(_ node: XCUIElementSnapshot) -> [CGRect] {
        [node.frame] + node.children.flatMap(frames)
    }
}
