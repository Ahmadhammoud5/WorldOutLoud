import XCTest

/// Native Live shell with simulator fixtures (`--native-live-test`): no real network, camera, speech or AI.
final class NativeUITests: XCTestCase {
    @MainActor func open(_ scenario: String = "success", extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication();app.launchArguments = ["--native-live-test",scenario] + extra;app.launch()
        XCTAssertTrue(app.tabBars.buttons["Home"].waitForExistence(timeout: 10))
        return app
    }
    /// Scrolls until the element exists and can be tapped (Form rows are created lazily).
    @MainActor func reveal(_ app: XCUIApplication, _ element: XCUIElement) {
        for _ in 0..<14 where !(element.exists && element.isHittable) { app.swipeUp() }
    }
    @MainActor func connect(_ app: XCUIApplication) {
        let address=app.textFields["native.address"];XCTAssertTrue(address.waitForExistence(timeout:5));reveal(app,address)
        address.tap();address.typeText("https://192.168.1.20:8443")
        let check=app.buttons["native.check"];reveal(app,check);check.tap()
        XCTAssertTrue(app.staticTexts["Ready to pair"].waitForExistence(timeout:5))
    }
    @MainActor func pair(_ app: XCUIApplication) {
        connect(app);let code=app.secureTextFields["native.code"];reveal(app,code);code.tap();code.typeText("123456")
        let pair=app.buttons["native.pair"];reveal(app,pair);pair.tap()
        XCTAssertTrue(app.staticTexts["Paired — awaiting consent"].waitForExistence(timeout:5))
    }
    @MainActor func startLive(_ app: XCUIApplication) { pair(app);consentAndStart(app) }
    @MainActor func consentAndStart(_ app: XCUIApplication) {
        let consent = app.switches["native.consent"]
        XCTAssertTrue(consent.waitForExistence(timeout:3));reveal(app,consent)
        // A long-label SwiftUI Toggle only flips when its switch is tapped, not its label.
        let control = consent.switches.firstMatch
        if control.exists { control.tap() } else { consent.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.5)).tap() }
        XCTAssertEqual(consent.value as? String,"1")
        let start=app.buttons["native.start"];reveal(app,start)
        XCTAssertTrue(start.isEnabled);start.tap()
        let shot = XCTAttachment(screenshot: app.screenshot());shot.name = "After explicit Start";shot.lifetime = .keepAlways;add(shot)
    }

    @MainActor func testPairingConsentNavigationAndDisconnect() throws {
        let app=open();pair(app)
        XCTAssertFalse(app.buttons["native.start"].isEnabled)              // consent is required first
        for tab in ["Voice","Memory","Help","Settings","Home"] {
            app.tabBars.buttons[tab].tap()
            XCTAssertTrue(app.tabBars.buttons[tab].isSelected, tab)
        }
        let disconnect=app.buttons["native.disconnect"];reveal(app,disconnect);disconnect.tap()
        XCTAssertTrue(app.secureTextFields["native.code"].waitForExistence(timeout:5))
    }
    @MainActor func testWrongCodeAndLockoutPresentation() {
        let app=open("locked");connect(app)
        let code=app.secureTextFields["native.code"];code.tap();code.typeText("123456");app.buttons["native.pair"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label CONTAINS %@","pairing locked")).firstMatch.waitForExistence(timeout:5))
    }
    @MainActor func testLargeTypeConnectionAccessibility() throws {
        let app=open(extra: ["-UIPreferredContentSizeCategoryName","UICTContentSizeCategoryAccessibilityXXXL"])
        XCTAssertTrue(app.textFields["native.address"].waitForExistence(timeout: 5))
        try app.settledAccessibilityAudit()
    }
    @MainActor func testLiveHomeShowsUnifiedAssistantAndStopFromHeader() throws {
        let app=open();startLive(app)
        XCTAssertTrue(app.staticTexts["Live"].waitForExistence(timeout:5))
        // Unified Live: warnings, camera card, status and conversation controls on one screen; never raw video.
        XCTAssertTrue(app.descendants(matching:.any)["live.phase"].waitForExistence(timeout:5))
        XCTAssertTrue(app.buttons["native.ask"].exists);XCTAssertTrue(app.descendants(matching:.any)["native.micToggle"].exists)
        XCTAssertFalse(app.images["native.preview"].exists)
        XCTAssertFalse(app.images["native.smoothPreview"].exists)
        app.tabBars.buttons["Voice"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label CONTAINS %@","Try asking")).firstMatch.waitForExistence(timeout:5))
        app.tabBars.buttons["Settings"].tap()
        let diagnostics=app.buttons["native.diagnostics"];reveal(app,diagnostics);XCTAssertTrue(diagnostics.exists);diagnostics.tap()
        XCTAssertTrue(app.staticTexts["Obstacle evidence on the latest frame"].waitForExistence(timeout:5))
        app.navigationBars.buttons.firstMatch.tap()
        let stop=app.navigationBars.buttons["native.stop"]
        XCTAssertTrue(stop.waitForExistence(timeout:3));stop.tap()
        app.tabBars.buttons["Home"].tap()
        XCTAssertTrue(app.staticTexts["Stopped"].waitForExistence(timeout:5))
        XCTAssertFalse(app.buttons["native.start"].isEnabled)
    }
    /// A denied microphone does not block Live; the camera streams and voice is disabled with guidance.
    @MainActor func testMicrophoneDeniedStartsCameraOnlyLive() {
        let app=open("permission-denied");startLive(app)
        XCTAssertTrue(app.staticTexts["Live"].waitForExistence(timeout:5))
        let status=app.descendants(matching:.any)["native.micStatus"]
        XCTAssertTrue(status.waitForExistence(timeout:5));XCTAssertTrue(status.label.contains("Microphone permission denied"))
        XCTAssertTrue(app.navigationBars.buttons["native.stop"].exists)
        XCTAssertFalse(app.buttons["native.ask"].isEnabled)
    }
    @MainActor func testMicrophoneSwitchBeforeAndDuringLive() throws {
        let app=open();pair(app)
        let toggle=app.descendants(matching:.any)["native.micToggle"]
        XCTAssertTrue(toggle.waitForExistence(timeout:3));reveal(app,toggle);toggle.tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label CONTAINS %@","does not request microphone permission")).firstMatch.waitForExistence(timeout:3))
        consentAndStart(app)
        XCTAssertTrue(app.staticTexts["Live"].waitForExistence(timeout:5))
        let status=app.descendants(matching:.any)["native.micStatus"]
        XCTAssertTrue(status.waitForExistence(timeout:5));XCTAssertEqual(status.label,"Microphone off")
        let liveToggle=app.descendants(matching:.any)["native.micToggle"];reveal(app,liveToggle);liveToggle.tap()       // on again during Live: same session
        expectation(for:NSPredicate(format:"label != %@","Microphone off"),evaluatedWith:status);waitForExpectations(timeout:5)
        XCTAssertTrue(app.navigationBars.buttons["native.stop"].exists)
        app.swipeDown();app.swipeDown()
        try app.settledAccessibilityAudit()
    }
    /// The session is replaced once automatically (web parity); a second expiry stops and requires consent again.
    @MainActor func testRepeatedSessionExpirationRequiresExplicitConsent() {
        let app=open("session-expired");startLive(app)
        XCTAssertTrue(app.staticTexts["Session expired — pair or start again"].waitForExistence(timeout:20))
        XCTAssertFalse(app.images["native.preview"].exists)
    }
    @MainActor func testSettingsControlsAndArabicRightToLeftInterface() throws {
        let app=open()
        app.tabBars.buttons["Settings"].tap()
        for id in ["settings.handsFree","settings.alerts","settings.screenReader","settings.lowPower"] {
            let control=app.switches[id];reveal(app,control);XCTAssertTrue(control.exists, id)
        }
        // Audit with Settings scrolled to its top, so no row is scrolled behind the opaque navigation bar
        // (XCUITest audits clipped scroll content at its geometric position, i.e. the bar's own pixels).
        for _ in 0..<14 { app.swipeDown() }
        try app.settledAccessibilityAudit()
        app.buttons["العربية"].firstMatch.tap()                            // not live: applies at once
        XCTAssertTrue(app.tabBars.buttons["الإعدادات"].waitForExistence(timeout:5))
        app.tabBars.buttons["الرئيسية"].tap()
        XCTAssertTrue(app.staticTexts["مرحبًا!"].waitForExistence(timeout:5))
        let shot = XCTAttachment(screenshot: app.screenshot());shot.name = "Arabic Home (RTL)";shot.lifetime = .keepAlways;add(shot)
        app.tabBars.buttons["المساعدة"].tap()
        XCTAssertTrue(app.staticTexts["الحدود والاستخدام الآمن"].waitForExistence(timeout:5) || app.buttons["الحدود والاستخدام الآمن"].exists)
        try app.settledAccessibilityAudit()
    }
}
