@preconcurrency import AVFoundation
import XCTest
@testable import WorldOutLoud

// Web-parity behaviour tests. Fixtures only: no real network, camera, microphone, speech engine or AI models.

// MARK: - Pure ports of the web services

@MainActor final class SpeechArbiterTests: XCTestCase {
    @MainActor private final class Player {
        var started: [String] = []; var pending: [String: (SpeechOutcome) -> Void] = [:]; var interrupts = 0
        func item(_ kind: SpeechKind, _ text: String, group: String? = nil, repeatable: Bool = false, at: Date? = nil, done: (@MainActor (SpeechOutcome) -> Void)? = nil) -> SpeechItem {
            SpeechItem(kind: kind, text: text, play: { [unowned self] finish in self.started.append(text); self.pending[text] = finish },
                       onDone: done, group: group, at: at, repeatable: repeatable)
        }
        func finish(_ text: String, _ outcome: SpeechOutcome = .spoken) { pending.removeValue(forKey: text)?(outcome) }
    }
    private var clock = Date()
    private func arbiter(_ p: Player) -> SpeechArbiter {
        var arbiter: SpeechArbiter!
        arbiter = SpeechArbiter(interruptPlayback: { [unowned p] in
            p.interrupts += 1
            // Real playback reports an interruption when it is stopped.
            for (text, done) in p.pending { p.pending[text] = nil; done(.interrupted) }
        }, now: { [unowned self] in self.clock })
        return arbiter
    }
    func testHigherPriorityFirstAndAnswerSentencesKeepOrder() {
        let p = Player(), a = arbiter(p)
        a.say(p.item(.notice, "ready"))
        a.say(p.item(.answer, "one", group: "g")); a.say(p.item(.answer, "two", group: "g")); a.say(p.item(.warning, "chair"))
        XCTAssertEqual(p.started, ["ready", "one"])          // an answer interrupts a notice (notices are lowest)
        p.finish("one"); XCTAssertEqual(p.started.last, "two")
        p.finish("two"); XCTAssertEqual(p.started.last, "chair")
        p.finish("chair"); XCTAssertFalse(a.busy)
    }
    func testUrgentInterruptsAnswerWhichResumes() {
        let p = Player(), a = arbiter(p)
        a.say(p.item(.answer, "long answer", group: "g"))
        a.say(p.item(.urgent, "Careful, something is very close."))
        XCTAssertEqual(p.started, ["long answer", "Careful, something is very close."])
        p.finish("Careful, something is very close.")
        XCTAssertEqual(p.started.last, "long answer")          // the interrupted sentence is spoken again
    }
    func testOrdinaryWarningNeverCutsAnAnswer() {
        let p = Player(), a = arbiter(p)
        a.say(p.item(.answer, "answer", group: "g")); a.say(p.item(.warning, "Chair ahead."))
        XCTAssertEqual(p.interrupts, 0); XCTAssertEqual(p.started, ["answer"])
        p.finish("answer"); XCTAssertEqual(p.started.last, "Chair ahead.")
    }
    func testSameNoticeIsNotRepeatedWithinEightSecondsUnlessRepeatable() {
        let p = Player(), a = arbiter(p); var outcome: SpeechOutcome?
        a.say(p.item(.notice, "My view is blurry.")); p.finish("My view is blurry.")
        a.say(p.item(.notice, "My view is blurry.", done: { outcome = $0 })); XCTAssertEqual(outcome, .repeat)
        a.say(p.item(.notice, "My view is blurry.", repeatable: true)); XCTAssertEqual(p.started.count, 2)
        p.finish("My view is blurry.")
        clock = clock.addingTimeInterval(9); a.say(p.item(.notice, "My view is blurry.")); XCTAssertEqual(p.started.count, 3)
    }
    func testStaleWarningIsDroppedAndCancelledAnswerIsNotResumed() {
        let p = Player(), a = arbiter(p); var dropped: SpeechOutcome?
        a.say(p.item(.answer, "first", group: "g"))
        a.say(p.item(.warning, "old warning", done: { dropped = $0 }))
        clock = clock.addingTimeInterval(7); p.finish("first")
        XCTAssertEqual(dropped, .dropped); XCTAssertFalse(a.busy)
        a.say(p.item(.answer, "superseded", group: "x")); a.cancel { $0.kind == .answer }
        XCTAssertFalse(a.busy); XCTAssertEqual(p.started.last, "superseded")
    }
}

final class LimitedNoticeTests: XCTestCase {
    func testPersistentReasonAnnouncedOnceThenRestoredAfterClearView() {
        var r = LimitedRecord(); let t0 = Date()
        XCTAssertNil(LimitedNotice.step(&r, reason: "dark", now: t0, canSpeak: true))
        XCTAssertNil(LimitedNotice.step(&r, reason: "dark", now: t0 + 2.9, canSpeak: true))
        XCTAssertEqual(LimitedNotice.step(&r, reason: "dark", now: t0 + 3, canSpeak: true), .notice("dark"))
        XCTAssertNil(LimitedNotice.step(&r, reason: "dark", now: t0 + 10, canSpeak: true))
        XCTAssertNil(LimitedNotice.step(&r, reason: nil, now: t0 + 11, canSpeak: true))
        XCTAssertEqual(LimitedNotice.step(&r, reason: nil, now: t0 + 13.5, canSpeak: true), .restored)
        // The same notice is not repeated within a minute even after recovering.
        _ = LimitedNotice.step(&r, reason: "dark", now: t0 + 20, canSpeak: true)
        XCTAssertNil(LimitedNotice.step(&r, reason: "dark", now: t0 + 24, canSpeak: true))
    }
    func testBusyVoiceDefersTheNotice() {
        var r = LimitedRecord(); let t0 = Date()
        _ = LimitedNotice.step(&r, reason: "blur", now: t0, canSpeak: false)
        XCTAssertNil(LimitedNotice.step(&r, reason: "blur", now: t0 + 4, canSpeak: false))
        XCTAssertEqual(LimitedNotice.step(&r, reason: "blur", now: t0 + 4.2, canSpeak: true), .notice("blur"))
    }
    func testConnectionLostAfterOneAndAHalfSecondsThenRestored() {
        var r = LimitedRecord(); let t0 = Date()
        XCTAssertNil(LimitedNotice.step(&r, reason: "offline", now: t0, canSpeak: true))
        XCTAssertEqual(LimitedNotice.step(&r, reason: "offline", now: t0 + 1.5, canSpeak: false), .connectionLost)
        XCTAssertEqual(LimitedNotice.step(&r, reason: nil, now: t0 + 3, canSpeak: false), .connectionRestored)
    }
}

final class LiveRulesTests: XCTestCase {
    private func alert(closer: Bool? = false, kind: String? = "named", priority: String? = "medium") -> NativeAlert {
        NativeAlert(id: 1, label: "chair", direction: "center", facing: "forward", closer: closer, text: "Chair ahead.", language: "en", kind: kind, priority: priority, reason: nil)
    }
    func testUrgentWarnings() {
        XCTAssertFalse(LiveRules.urgent(alert()))
        XCTAssertTrue(LiveRules.urgent(alert(closer: true)))
        XCTAssertTrue(LiveRules.urgent(alert(kind: "near_field")))
        XCTAssertTrue(LiveRules.urgent(alert(kind: "looming")))
        XCTAssertTrue(LiveRules.urgent(alert(priority: "high")))
    }
    func testFailedQuestionNotices() {
        XCTAssertEqual(LiveRules.notice(for: .noSpeech, detail: ""), .not_heard)
        XCTAssertEqual(LiveRules.notice(for: .busy, detail: ""), .busy)
        XCTAssertEqual(LiveRules.notice(for: .noEvidence, detail: "The camera view is too dark."), .view_dark)
        XCTAssertEqual(LiveRules.notice(for: .noEvidence, detail: "No matching historical evidence."), .no_memory)
        XCTAssertEqual(LiveRules.notice(for: .noEvidence, detail: "Hold the camera steady."), .view_unclear)
        XCTAssertEqual(LiveRules.notice(for: .noEvidence, detail: ""), .view_none)
        XCTAssertNil(LiveRules.notice(for: .answered, detail: ""))
        XCTAssertEqual(NativeLiveModel.outcome(of: NativeHTTPFailure(status: 404, detail: "No fresh camera view; too dark")).0, .noEvidence)
        XCTAssertEqual(NativeLiveModel.outcome(of: NativeAPIError.http(422)).0, .noSpeech)
        XCTAssertEqual(NativeLiveModel.outcome(of: NativeAPIError.http(401)).0, .session)
        XCTAssertEqual(NativeLiveModel.outcome(of: NativeAPIError.connection).0, .failed)
    }
    func testCameraElevationAndMovement() {
        XCTAssertEqual(DeviceTilt.cameraElevation(gravityZ: 0), 0, accuracy: 0.001)       // upright portrait: level
        XCTAssertEqual(DeviceTilt.cameraElevation(gravityZ: -1), -90, accuracy: 0.001)    // flat, screen up: camera down
        XCTAssertEqual(DeviceTilt.cameraElevation(gravityZ: 0.5), 30, accuracy: 0.001)
        XCTAssertNil(DeviceTilt.moving(magnitudes: Array(repeating: 9.81, count: 5)))
        XCTAssertEqual(DeviceTilt.moving(magnitudes: Array(repeating: 9.81, count: 20)), false)
        XCTAssertEqual(DeviceTilt.moving(magnitudes: (0..<20).map { 9.81 + ($0 % 2 == 0 ? 1.5 : -1.5) }), true)
    }
}

final class LiveAudioAndPreviewTests: XCTestCase {
    func testCuesAreBoundedPCMWaves() {
        for cue in LiveCue.allCases {
            let wav = cue.wav(sampleRate: 8000)
            XCTAssertEqual(String(decoding: wav.prefix(4), as: UTF8.self), "RIFF")
            XCTAssertEqual(wav.count, 44 + Int(cue.duration * 8000) * 2)
            XCTAssertLessThan(cue.duration, 0.4)
        }
        XCTAssertEqual(LiveCue.warning.tones.map(\.frequency), [880, 660])
        XCTAssertEqual(LiveCue.ready.tones.map(\.frequency), [1046]); XCTAssertEqual(LiveCue.sent.tones.map(\.frequency), [523])
    }
    func testDeviceFacesArePaddedAndServerBoxesFlipAndGrowWithAge() {
        let face = CGRect(x: 0.4, y: 0.5, width: 0.2, height: 0.2)     // Vision: normalized, origin bottom-left
        let masks = SmoothPreviewRenderer.masks(faces: [face], server: [[0.1, 0.1, 0.3, 0.3]], serverAge: 0, mosaic: false, width: 100, height: 100)
        XCTAssertEqual(masks.count, 2)
        XCTAssertEqual(masks[0].rect.minX, 40 - 7, accuracy: 0.01); XCTAssertEqual(masks[0].rect.width, 20 + 14, accuracy: 0.01)
        XCTAssertEqual(masks[0].rect.height, 20 + 2.3 * 7, accuracy: 0.01)
        // Server box 10..30 from the top = 70..90 from the bottom, widened by 15 % of its size on each side.
        XCTAssertEqual(masks[1].rect.minY, 70 - 3, accuracy: 0.01); XCTAssertEqual(masks[1].rect.width, 20 * 1.3, accuracy: 0.01)
        let older = SmoothPreviewRenderer.masks(faces: [], server: [[0.1, 0.1, 0.3, 0.3]], serverAge: 1, mosaic: false, width: 100, height: 100)
        XCTAssertEqual(older[0].rect.width, 20 * 2.3, accuracy: 0.01)
        let mosaic = SmoothPreviewRenderer.masks(faces: [face], server: [], serverAge: 2, mosaic: true, width: 100, height: 100)
        XCTAssertEqual(mosaic[0].rect.width, 40, accuracy: 0.01)
    }

    // MARK: Privacy blur (backend privacy.blur_regions / web blurBox)
    /// 200×120 RGBA bitmap filled by `pixel(x, y)` (rows bottom to top, as CGContext draws).
    private func bitmap(_ pixel: (Int, Int) -> UInt8) -> CGContext {
        let context = CGContext(data: nil, width: 200, height: 120, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        for y in 0..<120 { for x in 0..<200 {
            let v = CGFloat(pixel(x, y)) / 255
            context.setFillColor(CGColor(red: v, green: v, blue: 1 - v, alpha: 1)); context.fill(CGRect(x: x, y: y, width: 1, height: 1))
        } }
        return context
    }
    /// Red channel inside `rect` (bitmap coordinates), read back from the context's memory.
    private func reds(_ context: CGContext, _ rect: CGRect) -> [Double] {
        let image = context.makeImage()!
        let data = CFDataGetBytePtr(image.dataProvider!.data)!
        var values: [Double] = []
        for y in Int(rect.minY)..<Int(rect.maxY) { for x in Int(rect.minX)..<Int(rect.maxX) {
            let row = image.height - 1 - y   // memory rows run top to bottom
            values.append(Double(data[row * image.bytesPerRow + x * 4]))
        } }
        return values
    }
    func testPrivacyBlurRemovesFaceDetailIrreversibly() {
        let box = CGRect(x: 60, y: 30, width: 60, height: 60)
        // A smooth background, with or without fine "face" detail (a checkerboard of ±60) inside the box.
        let base: (Int, Int) -> Int = { x, y in 90 + x / 4 + y / 3 }
        let plain = bitmap { x, y in UInt8(base(x, y)) }
        let detailed = bitmap { x, y in UInt8(max(0, min(255, base(x, y) + (box.contains(CGPoint(x: x, y: y)) ? ((x + y) % 2 == 0 ? 60 : -60) : 0)))) }
        XCTAssertEqual(SmoothPreviewRenderer.privacyBlur([box], in: plain), 1)
        XCTAssertEqual(SmoothPreviewRenderer.privacyBlur([box], in: detailed), 1)
        let a = reds(plain, box), b = reds(detailed, box)
        // Only a few averages are kept: the fine detail leaves (almost) no trace, and neighbouring pixels are smooth.
        XCTAssertLessThan(zip(a, b).map { abs($0 - $1) }.max()!, 12)
        let steps = (1..<b.count).map { abs(b[$0] - b[$0 - 1]) }.filter { $0 < 100 }   // skip row wraps
        XCTAssertLessThan(steps.reduce(0, +) / Double(steps.count), 3)
    }
    func testPrivacyBlurKeepsFarPixelsAndClipsBoxesAtTheEdge() {
        let context = bitmap { x, y in UInt8((x * 7 + y * 13) % 256) }
        let before = reds(context, CGRect(x: 0, y: 0, width: 20, height: 120))
        XCTAssertEqual(SmoothPreviewRenderer.privacyBlur([CGRect(x: 150, y: 80, width: 80, height: 60)], in: context), 1)   // partly outside
        XCTAssertEqual(reds(context, CGRect(x: 0, y: 0, width: 20, height: 120)), before)   // far away: untouched
        let mask = SmoothPreviewRenderer.featherMask(region: CGRect(x: 0, y: 0, width: 40, height: 40), box: CGRect(x: 10, y: 10, width: 20, height: 20), pad: 5)!
        XCTAssertEqual(mask.width, 40)
    }
}

final class LiveMotionEstimateTests: XCTestCase {
    /// A smooth, textured view (real camera images are smooth at 80×45; the web estimator relies on that).
    private func scene(seed: Int) -> [UInt8] {
        let p = Double(seed)
        return (0..<(80 * 45)).map { i in
            let x = Double(i % 80), y = Double(i / 80)
            return UInt8(max(0, min(255, 128 + 50 * sin(x / 4.3 + p) + 40 * cos(y / 3.1 + x / 11 + p) + 30 * sin((x + y) / 7.7))))
        }
    }
    private func noise(seed: Int) -> [UInt8] {
        var generator = seed
        return (0..<(80 * 45)).map { _ in generator = (generator &* 1103515245 &+ 12345) & 0x7fffffff; return UInt8((generator >> 16) & 0xff) }
    }
    /// Content at p moves to p + (dx, dy).
    private func moved(_ a: [UInt8], dx: Int, dy: Int) -> [UInt8] {
        var b = [UInt8](repeating: 0, count: a.count)
        for y in 0..<45 { for x in 0..<80 { let sx = x - dx, sy = y - dy
            b[y * 80 + x] = (0..<80).contains(sx) && (0..<45).contains(sy) ? a[sy * 80 + sx] : 0 } }
        return b
    }
    func testRecoversCameraShiftAndFollowsIt() {
        let a = scene(seed: 7), b = moved(a, dx: 5, dy: -3)
        let e = LiveMotionEstimate.shift(from: a, to: b)
        XCTAssertEqual(e.dx, 5); XCTAssertEqual(e.dy, -3); XCTAssertTrue(LiveMotionEstimate.followed(e)); XCTAssertFalse(LiveMotionEstimate.sceneCut(e))
        XCTAssertEqual(LiveMotionEstimate.shift(from: a, to: a).error, 0)
    }
    func testDifferentViewIsASceneCut() {
        let e = LiveMotionEstimate.shift(from: scene(seed: 1), to: noise(seed: 99))
        XCTAssertTrue(LiveMotionEstimate.sceneCut(e)); XCTAssertFalse(LiveMotionEstimate.followed(e))
    }
    func testFollowedServerBoxesMoveWithTheCameraAndWidenLess() {
        let masks = SmoothPreviewRenderer.masks(faces: [], server: [[0.1, 0.1, 0.3, 0.3]], serverAge: 0, mosaic: false, width: 100, height: 100,
                                                shift: (0.1, 0.2), followed: true)
        XCTAssertEqual(masks[0].rect.minX, 20 - 2, accuracy: 0.01)        // moved 10 px right, widened 10 %
        XCTAssertEqual(masks[0].rect.width, 20 * 1.2, accuracy: 0.01)
        XCTAssertEqual(masks[0].rect.minY, 100 - 50 - 2, accuracy: 0.01) // moved 20 px down (top-left origin)
    }
    func testThumbnailFromAJPEG() {
        let image = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 90)).image { context in
            UIColor.white.setFill(); context.fill(CGRect(x: 0, y: 0, width: 160, height: 45))
            UIColor.black.setFill(); context.fill(CGRect(x: 0, y: 45, width: 160, height: 45))
        }
        let thumb = LiveMotionEstimate.thumb(jpeg: image.jpegData(compressionQuality: 0.9)!)
        XCTAssertEqual(thumb?.count, 80 * 45)
        XCTAssertGreaterThan(Int(thumb![2 * 80 + 40]), 200); XCTAssertLessThan(Int(thumb![42 * 80 + 40]), 50)   // rows run top to bottom
    }
}

final class LivePreferencesAndStringsTests: XCTestCase {
    func testDefaultsMatchTheWebAndInvalidValuesFallBack() throws {
        let p = LivePreferences()
        XCTAssertEqual(p.language, .en); XCTAssertFalse(p.autoDetect)
        XCTAssertTrue(p.alertsOn && p.speakAlerts && p.facingAuto && p.handsFree && p.speakAnswers && p.cues)
        XCTAssertFalse(p.facingForward || p.screenReader || p.lowPower || p.reduceMotion)
        XCTAssertEqual(p.theme, .system); XCTAssertEqual(p.textSize, .standard); XCTAssertEqual(p.camera, .back)
        let decoded = try JSONDecoder().decode(LivePreferences.self, from: Data(#"{"language":"ar","alertsOn":false,"theme":"neon","speechRate":9}"#.utf8))
        XCTAssertEqual(decoded.language, .ar); XCTAssertFalse(decoded.alertsOn); XCTAssertEqual(decoded.theme, .system); XCTAssertEqual(decoded.speechRate, 0.65)
        XCTAssertTrue(decoded.cues)
        var sr = LivePreferences(); sr.screenReader = true
        XCTAssertFalse(sr.voiceAnswers); XCTAssertFalse(sr.voiceAlerts)
    }
    func testEveryLanguageHasEveryNoticePhaseAndHelpSection() {
        for language in UILanguage.allCases {
            for key in NoticeKey.allCases { XCTAssertFalse(key.text(language).isEmpty, "\(key) \(language)") }
            for phase in LivePhase.allCases { XCTAssertFalse(phase.copy(language).title.isEmpty, "\(phase) \(language)") }
            for notice in [ClientNotice.connection_lost, .connection_restored, .camera_unavailable] { XCTAssertFalse(notice.text(language).isEmpty) }
            XCTAssertEqual(LiveHelp.sections(language).map(\.id), LiveHelp.sections(.en).map(\.id))
            XCTAssertEqual(Set(language.text.limitedReasons.keys), Set(LiveText.en.limitedReasons.keys))
        }
        XCTAssertNotEqual(LiveText.fr.startCamera, LiveText.en.startCamera); XCTAssertTrue(UILanguage.ar.isRTL)
        XCTAssertEqual(NativeLiveModel.readyText("fr"), NoticeKey.ready.text(.fr))
    }
}

// MARK: - Wire contract

actor LiveStubTransport: HTTPTransport {
    var requests: [URLRequest] = []
    let status: Int; let body: Data; let headers: [String: String]
    init(_ body: String, status: Int = 200, headers: [String: String] = [:]) { self.body = Data(body.utf8); self.status = status; self.headers = headers }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        return (body, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: headers)!)
    }
    func last() -> URLRequest? { requests.last }
}

@MainActor final class LiveWireTests: XCTestCase {
    let origin = URL(string: "https://192.168.1.20:8443")!
    let session = NativeSession(id: "00000000-0000-0000-0000-000000000001", token: String(repeating: "t", count: 43), expires_at: "2099-01-01T00:00:00Z", protocol: "1.0")
    static let answer = #"{"question":"What is ahead?","answer":"A door. It has a sign.","language":"en","evidence_mode":"current","evidence_source":"live","frame_id":null,"sampled_at":"2026-11-26T10:00:00Z","total_seconds":1.2,"transcription_seconds":0.2,"answering_seconds":0.9,"vision_model":"qwen","speech_model":"faster-whisper-base","question_id":5,"evidence_age_seconds":0.4,"frame_sequence":12,"memory":{"text":"Room 204","kind":"sign","door":"text_on_door","confidence":0.91,"seen_at":"2026-11-26T09:59:00Z","alternatives":[],"other_readings":[]},"speech_model_note":null}"#

    func testStreamedAnswerDeliversSentencesThenTheFinalAnswer() async throws {
        let ndjson = """
        {"type":"phrase","index":0,"text":"A door.","language":"en"}
        {"type":"phrase","index":1,"text":"It has a sign.","language":"en"}
        {"type":"answer","response":\(Self.answer),"phrases":2,"complete":true,"first_phrase_seconds":0.8}

        """
        let stub = LiveStubTransport(ndjson, headers: ["Content-Type": "application/x-ndjson"])
        var phrases: [String] = []
        let (answer, info) = try await NativeAPI(origin: origin, transport: stub).askStreaming(audio: Data([1, 2]), session: session, language: "en", mode: "auto", frameID: nil) { phrases.append($0.text) }
        XCTAssertEqual(phrases, ["A door.", "It has a sign."]); XCTAssertEqual(info?.complete, true); XCTAssertEqual(info?.phrases, 2)
        XCTAssertEqual(answer.question_id, 5); XCTAssertEqual(answer.memory?.text, "Room 204"); XCTAssertEqual(answer.frame_sequence, 12)
        let body = String(decoding: await stub.last()!.httpBody!, as: UTF8.self)
        for field in ["name=\"stream\"\r\n\r\ntrue", "name=\"speech\"\r\n\r\nlocal", "name=\"mode\"\r\n\r\nauto", "name=\"language_hint\"\r\n\r\nen"] { XCTAssertTrue(body.contains(field), field) }
        XCTAssertFalse(body.contains("name=\"image\""))
    }
    func testStreamErrorAndHTTPDetailAreTyped() async {
        let api = NativeAPI(origin: origin, transport: LiveStubTransport(#"{"type":"error","status":503,"detail":"Model unavailable"}"#))
        do { _ = try await api.askStreaming(audio: Data([1]), session: session, language: nil, mode: "auto", frameID: nil) { _ in }; XCTFail() }
        catch { XCTAssertEqual(error as? NativeHTTPFailure, NativeHTTPFailure(status: 503, detail: "Model unavailable")) }
        let missing = NativeAPI(origin: origin, transport: LiveStubTransport(#"{"detail":"No fresh camera view: too dark"}"#, status: 404))
        do { _ = try await missing.askStreaming(audio: Data([1]), session: session, language: nil, mode: "auto", frameID: nil) { _ in }; XCTFail() }
        catch { XCTAssertEqual(error as? NativeHTTPFailure, NativeHTTPFailure(status: 404, detail: "No fresh camera view: too dark")) }
    }
    func testFrameUploadSendsDirectionTiltAndMovement() async throws {
        let stub = LiveStubTransport(#"{"sequence":9,"acknowledgment":"processed","stored":false}"#)
        let frame = StreamingFrame(sequence: 3, capturedUptime: 1, image: CameraFrame(jpegData: Data([1, 2, 3]), receivedAt: Date(), presentationTimeSeconds: 1, width: 4, height: 4))
        _ = try await NativeAPI(origin: origin, transport: stub).upload(frame: frame, session: session, sequence: 9, facing: "forward", pitch: -12.34, moving: true)
        let body = String(decoding: await stub.last()!.httpBody!, as: UTF8.self)
        for field in ["name=\"sequence\"\r\n\r\n9\r\n", "name=\"camera_facing\"\r\n\r\nforward", "name=\"camera_pitch\"\r\n\r\n-12.3", "name=\"device_moving\"\r\n\r\n1"] { XCTAssertTrue(body.contains(field), field) }
    }
    func testAcknowledgmentDecodesAwarenessQualityAndPrivacyLeniently() throws {
        let json = #"{"sequence":1,"acknowledgment":"processed","stored":true,"id":4,"sampled_at":"2026-11-26T10:00:00.123456+00:00","current_ready":true,"detail_wanted":true,"quality":{"usable":false,"issue":"motion_blur","sharpness":40,"baseline":null,"brightness":90,"sharpness_floor":20},"privacy":{"status":"redacted","regions":1,"boxes":[[0.1,0.1,0.2,0.2]],"candidates":"unexpected"},"awareness":{"status":"active","reason":null,"alerts":[{"id":7,"label":"chair","direction":"center","facing":"forward","closer":true,"text":"Careful, the chair ahead is getting closer.","language":"en","kind":"named","priority":"high"}],"obstacles":[{"label":"chair","direction":"center"}],"hazard":{"detected":"not a number"},"limited":null},"timings_ms":{"total":80.5}}"#
        let ack = try JSONDecoder().decode(NativeFrameAck.self, from: Data(json.utf8))
        XCTAssertEqual(ack.awareness?.alerts.first?.id, 7); XCTAssertEqual(ack.awareness?.obstacles.count, 1); XCTAssertNil(ack.awareness?.hazard)
        XCTAssertEqual(ack.quality?.issue, "motion_blur"); XCTAssertEqual(ack.privacy?.boxes?.first, [0.1, 0.1, 0.2, 0.2]); XCTAssertNil(ack.privacy?.candidates)
        XCTAssertEqual(ack.detail_wanted, true); XCTAssertEqual(ack.timings_ms?["total"], 80.5)
        XCTAssertNotNil(ack.sampled_at.flatMap(NativeAPI.date))
    }
    func testSessionStatusListsTheLaptopNaturalVoices() throws {
        let json = #"{"expires_at":"2099-01-01T00:00:00Z","detector":"yolo26n","ocr_enabled":true,"model_readiness":"unknown","speech_voices":{"fr":"fr_FR-siwis-medium","ar":"ar_JO-kareem-medium"},"speech_natural_voices":{"en":"kokoro-af_heart","fr":"kokoro-ff_siwis"}}"#
        let status = try JSONDecoder().decode(NativeSessionStatus.self, from: Data(json.utf8))
        XCTAssertEqual(status.speech_natural_voices?["en"], "kokoro-af_heart")
        XCTAssertEqual(status.speech_voices?["en"], nil)                     // Piper never had English
        let older = try JSONDecoder().decode(NativeSessionStatus.self, from: Data(#"{"expires_at":"2099-01-01T00:00:00Z"}"#.utf8))
        XCTAssertNil(older.speech_natural_voices)                             // older backend: the choice falls back to iOS voices
    }
    func testMemoryEventsFramesQuestionsAndLanguage() async throws {
        let frames = try JSONDecoder().decode([NativeStoredFrame].self, from: Data(#"[{"id":3,"sampled_at":"2026-11-26T10:00:00Z","width":960,"height":540,"detector":"yolo26n","ocr_text":"EXIT","objects":[{"label":"door","confidence":0.8,"x1":1,"y1":2,"x2":3,"y2":4}],"ocr_evidence":{"language":"en","text":"EXIT","lines":[{"coordinates":[[0,0],[1,0],[1,1],[0,1]]}],"coordinate_system":{}}}]"#.utf8))
        XCTAssertEqual(frames.first?.objects.first?.label, "door"); XCTAssertEqual(frames.first?.ocr_evidence?.lines?.count, 1)
        let events = try JSONDecoder().decode([NativeEvent].self, from: Data(#"[{"id":1,"frame_id":3,"text":"Room 204","kind":"sign","confidence":0.9,"language":"en","door":"text_on_door","room_numbers":["204"],"first_seen":"x","last_seen":"2026-11-26T10:00:00Z"}]"#.utf8))
        XCTAssertEqual(events.first?.door, "text_on_door")
        let questions = try JSONDecoder().decode([NativeQuestionRecord].self, from: Data(#"[{"id":2,"received_at":"2026-11-26T10:00:00Z","frame_id":null,"evidence_mode":"historical","response":{"question":"Q","answer":"A","language":"fr"}}]"#.utf8))
        XCTAssertEqual(questions.first?.response?.language, "fr")
        let stub = LiveStubTransport(#"{"language":"fr","ocr_enabled":true}"#)
        let confirmed = try await NativeAPI(origin: origin, transport: stub).setLanguage("fr", session: session)
        XCTAssertTrue(confirmed)
        let request = await stub.last()!
        XCTAssertEqual(request.url?.path, "/sessions/\(session.id)/language"); XCTAssertEqual(request.httpMethod, "POST")
    }
}

// MARK: - Live model behaviour (fixtures)

@MainActor private struct PMic: MicrophoneAccess { var permission: MicrophonePermission { .granted }; func request() async -> Bool { true } }
@MainActor private struct PCameraAccess: CameraAccess { var authorization: AVAuthorizationStatus { .authorized }; func requestPermission() async -> Bool { true } }
private final class PCamera: CameraSessionControlling, @unchecked Sendable {
    let session = AVCaptureSession(); private let lock = NSLock(); private var sample: StreamingFrame?
    var latestFrame: CameraFrame? { latestStreamingFrame?.image }
    var latestStreamingFrame: StreamingFrame? { lock.withLock { sample } }
    func publish(_ n: UInt64) { lock.withLock { sample = StreamingFrame(sequence: n, capturedUptime: ProcessInfo.processInfo.systemUptime, image: CameraFrame(jpegData: Data([0xff,0xd8,0xff,0xd9]), receivedAt: Date(), presentationTimeSeconds: 1, width: 32, height: 24)) } }
    func start(report: @escaping @Sendable (CameraStatus) -> Void) { report(.running) }
    func stop() { lock.withLock { sample = nil } }
}
private actor PRecorder: AudioRecording {
    var starts = 0, active = false, power: Float = -50
    let url = FileManager.default.temporaryDirectory.appendingPathComponent("parity-\(UUID()).m4a")
    func set(_ value: Float) { power = value }
    func start(events: @escaping @Sendable (RecordingEvent) -> Void) throws { starts += 1; active = true; try Data("fixture audio".utf8).write(to: url) }
    func progress() -> RecordingProgress { RecordingProgress(duration: 1, sizeBytes: 64, averagePower: active ? power : nil) }
    func stop() throws -> VoiceRecording { active = false; return VoiceRecording(fileURL: url, duration: 1, sizeBytes: 64, mimeType: "audio/mp4") }
    func cancel() throws { active = false; try? FileManager.default.removeItem(at: url) }
}
@MainActor private final class PSpeech: AnswerSpeechDriving {
    var spoken: [String] = []; private var done: (@MainActor (SpeechEvent) -> Void)?
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent) -> Void) throws { spoken.append(text); done = completion }
    func stop() { done = nil }
    func finish() { let d = done; done = nil; d?(.finished) }
}
/// Programmable backend fixture: frame acknowledgments, streamed answers, language changes, outages.
private actor PTransport: HTTPTransport {
    var frameBodies: [String] = []          // consumed one per upload; afterwards a plain acknowledgment
    var askBody = #"{"question":"What is ahead?","answer":"A desk.","language":"en","evidence_mode":"current","evidence_source":"live","frame_id":null,"sampled_at":null,"total_seconds":1,"transcription_seconds":0.2,"answering_seconds":0.5,"vision_model":null,"speech_model":"base"}"#
    var askStatus = 200
    var offline = false
    var uploads: [String] = []
    var asks = 0
    var languages: [String] = []
    func queueFrame(_ body: String) { frameBodies.append(body) }
    func setAsk(_ body: String, status: Int = 200) { askBody = body; askStatus = status }
    func setOffline(_ value: Bool) { offline = value }
    func send(_ r: URLRequest) async throws -> (Data, URLResponse) {
        let path = r.url!.path; var status = 200; var body = "{}"
        if path == "/health" { body = #"{"status":"ok"}"# }
        else if path == "/native/pair" { body = #"{"token":"abcdefghijklmnopqrstuvwxyz1234567890","expires_in":28800,"protocol":"1.0"}"# }
        else if r.httpMethod == "DELETE" { status = 204; body = "" }
        else if path == "/native/session" { status = 201; body = #"{"id":"00000000-0000-0000-0000-000000000001","token":"abcdefghijklmnopqrstuvwxyz1234567890","expires_at":"2099-01-01T00:00:00Z","protocol":"1.0"}"# }
        else if path.hasSuffix("/frames") && r.httpMethod == "POST" {
            if offline { throw URLError(.notConnectedToInternet) }
            let text = String(decoding: r.httpBody!, as: UTF8.self); uploads.append(text)
            let start = text.range(of: "name=\"sequence\"\r\n\r\n")!.upperBound
            let n = UInt64(text[start...].prefix(while: { $0.isNumber }))!
            let template = frameBodies.isEmpty ? #"{"acknowledgment":"processed","stored":false,"reason":"duplicate","privacy":{"status":"failed"},"awareness":{"status":"active","reason":null,"alerts":[],"obstacles":[]}}"# : frameBodies.removeFirst()
            body = template.replacingOccurrences(of: "{\"acknowledgment\"", with: "{\"sequence\":\(n),\"acknowledgment\"")
        }
        else if path.hasSuffix("/assistant/ask") { asks += 1; status = askStatus; body = askBody }
        else if path.hasSuffix("/language") {
            let value = (try? JSONSerialization.jsonObject(with: r.httpBody!) as? [String: String])?["language"] ?? ""
            languages.append(value); body = "{\"language\":\"\(value)\"}"
        }
        else if path.hasSuffix("/frames") || path.hasSuffix("/events") || path.hasSuffix("/questions") { body = "[]" }
        else if path.hasSuffix("runtime") { body = #"{"qwen_loaded":true,"qwen_gpu_fraction":1,"whisper":{"model":"base","device":"cpu"}}"# }
        else { body = #"{"expires_at":"2099-01-01T00:00:00Z","detector":"yolo26n","ocr_enabled":true,"model_readiness":"unknown","last_sequence":0}"# }
        return (Data(body.utf8), HTTPURLResponse(url: r.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
}

@MainActor final class LiveModelParityTests: XCTestCase {
    private let fast = NativeVoiceActivity.Options(calibration: 0.4, start: 0.2, endSilence: 0.6, minSpeech: 0.4, maxUtterance: 25, idleRecycle: 12)
    private let suite = "LiveModelParityTests"
    private struct Rig { let m: NativeLiveModel; let t: PTransport; let c: PCamera; let r: PRecorder; let s: PSpeech }
    override func setUp() { UserDefaults(suiteName: suite)!.removePersistentDomain(forName: suite) }
    private func eventually(_ timeout: Double = 6, _ what: String = "", _ condition: @MainActor () -> Bool) async throws {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end { if condition() { return }; try await Task.sleep(for: .milliseconds(40)) }
        XCTFail("Expected state did not arrive \(what)")
    }
    private func eventuallyAsync(_ condition: () async -> Bool) async throws {
        for _ in 0..<150 { if await condition() { return }; try await Task.sleep(for: .milliseconds(40)) }; XCTFail("Expected state did not arrive")
    }
    private func rig(mic: Bool = true) async throws -> Rig {
        let t = PTransport(), c = PCamera(), r = PRecorder(), s = PSpeech()
        let camera = CameraManager(access: PCameraAccess(), controller: c, isSimulator: false)
        let defaults = UserDefaults(suiteName: suite)!
        let m = NativeLiveModel(transport: t, voice: VoiceRecordingModel(access: PMic(), driver: r), speech: AnswerSpeechService(driver: s),
                                microphone: PMic(), cameraFactory: { _ in camera }, voiceActivity: fast, defaults: defaults)
        if !mic { m.setMicrophone(false) }
        m.address = "https://192.168.1.20:8443"; m.check(); try await eventually { m.state == .ready }
        m.code = "123456"; m.pair(); try await eventually { m.isPaired }
        m.consent = true; m.start(); try await eventually { m.state == .live }
        return Rig(m: m, t: t, c: c, r: r, s: s)
    }
    private func listening(_ x: Rig) async throws {
        try await eventually(6, "ready notice") { x.s.spoken.first == NativeLiveModel.readyText("en") }; x.s.finish()
        try await eventuallyAsync { await x.r.active }; try await eventually { x.m.micStatus == .listening }
        try await Task.sleep(for: .milliseconds(500))
    }
    private static func alertAck(_ text: String, id: Int = 7, closer: Bool = false) -> String {
        #"{"acknowledgment":"processed","stored":false,"reason":"duplicate","current_ready":true,"privacy":{"status":"redacted","regions":0,"boxes":[]},"awareness":{"status":"active","reason":null,"obstacles":[{"label":"chair","direction":"center"}],"alerts":[{"id":\#(id),"label":"chair","direction":"center","facing":"forward","closer":\#(closer),"text":"\#(text)","language":"en","kind":"named","priority":"medium"}]}}"#
    }

    func testObstacleWarningIsShownVibratedAndSpokenProactively() async throws {
        let x = try await rig(mic: false); defer { x.m.stop(disconnect: true) }
        await x.t.queueFrame(Self.alertAck("Chair ahead."))
        x.c.publish(1)
        try await eventually(6, "warning spoken") { x.s.spoken.contains("Chair ahead.") }
        XCTAssertEqual(x.m.banner?.text, "Chair ahead.")
        XCTAssertTrue(x.m.warningLog.contains { $0.outcome.hasPrefix("#7 received") })
        XCTAssertEqual(x.m.phase, .warning)
        x.s.finish()
        try await eventually { x.m.warningLog.contains { $0.outcome.hasPrefix("#7 spoken") } }
        let uploads = await x.t.uploads
        XCTAssertTrue(uploads.first?.contains("name=\"camera_facing\"\r\n\r\nforward") == true)   // back camera points where the user walks
    }
    func testWarningsWaitForTheUsersQuestionThenPlayWhileTheAnswerIsPrepared() async throws {
        let x = try await rig(); defer { x.m.stop(disconnect: true) }
        try await listening(x)
        await x.r.set(-10); try await eventually { x.m.hearing }
        await x.t.queueFrame(Self.alertAck("Table ahead.", id: 8))
        x.c.publish(2)
        try await eventually { x.m.banner != nil }
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertFalse(x.s.spoken.contains("Table ahead."))              // never talks over the question
        XCTAssertTrue(x.m.hearing)
        await x.r.set(-50)
        try await eventuallyAsync { await x.t.asks == 1 }
        try await eventually { x.s.spoken.contains("Table ahead.") }
    }
    func testSpeechOffGivesToneOnlyAndScreenReaderAnnouncement() async throws {
        let x = try await rig(mic: false); defer { x.m.stop(disconnect: true) }
        x.m.update { $0.speakAlerts = false }
        await x.t.queueFrame(Self.alertAck("Bag ahead.", id: 9))
        x.c.publish(3)
        try await eventually { x.m.warningLog.contains { $0.outcome == "tone only (speech off)" } }
        XCTAssertFalse(x.s.spoken.contains("Bag ahead.")); XCTAssertTrue(x.m.announcement.hasPrefix("Bag ahead."))
    }
    func testAnswerIsSpokenSentenceBySentenceWithoutRepeatingTheFinal() async throws {
        let x = try await rig(); defer { x.m.stop(disconnect: true) }
        let final = #"{"question":"What is ahead?","answer":"A door. It is open.","language":"en","evidence_mode":"current","evidence_source":"live","frame_id":null,"sampled_at":null,"total_seconds":1,"transcription_seconds":0.2,"answering_seconds":0.5,"vision_model":null,"speech_model":"base"}"#
        await x.t.setAsk("{\"type\":\"phrase\",\"index\":0,\"text\":\"A door.\",\"language\":\"en\"}\n{\"type\":\"phrase\",\"index\":1,\"text\":\"It is open.\",\"language\":\"en\"}\n{\"type\":\"answer\",\"response\":\(final),\"phrases\":2,\"complete\":true}\n")
        try await listening(x)
        await x.r.set(-10); try await eventually { x.m.hearing }; try await Task.sleep(for: .milliseconds(600)); await x.r.set(-50)
        try await eventually { x.s.spoken.last == "A door." }
        try await eventually { x.m.answer?.answer == "A door. It is open." }
        x.s.finish(); try await eventually { x.s.spoken.last == "It is open." }
        x.s.finish(); try await Task.sleep(for: .milliseconds(400))
        XCTAssertFalse(x.s.spoken.contains("A door. It is open."))
        XCTAssertEqual(x.m.turns.count, 1)
    }
    func testFailedQuestionIsExplainedOutLoudAndNeverRetried() async throws {
        let x = try await rig(); defer { x.m.stop(disconnect: true) }
        await x.t.setAsk(#"{"detail":"No fresh camera view: the camera view is too dark."}"#, status: 404)
        try await listening(x)
        await x.r.set(-10); try await eventually { x.m.hearing }; try await Task.sleep(for: .milliseconds(600)); await x.r.set(-50)
        try await eventually { x.s.spoken.last == NoticeKey.view_dark.text(.en) }
        try await Task.sleep(for: .milliseconds(500))
        let asks = await x.t.asks; XCTAssertEqual(asks, 1)
        XCTAssertTrue(x.m.lastError?.contains("too dark") == true)
    }
    func testLanguageChangeIsConfirmedByTheBackendThenAnnouncedInTheNewLanguage() async throws {
        let x = try await rig(mic: false); defer { x.m.stop(disconnect: true) }
        x.m.selectLanguage(.fr)
        XCTAssertEqual(x.m.phase, .switching)
        try await eventually { x.m.prefs.language == .fr && x.m.switchingLanguage == nil }
        let languages = await x.t.languages; XCTAssertEqual(languages, ["fr"])
        XCTAssertEqual(x.m.text.startCamera, LiveText.fr.startCamera)
        // The new language confirms itself out loud (web: sayNotice('ready') after the switch).
        try await eventually { x.s.spoken.last == NoticeKey.ready.text(.fr) }
        XCTAssertFalse(x.s.spoken.contains(NoticeKey.ready.text(.en)))
    }
    func testConnectionLossIsAnnouncedByThePhoneAndRecoveryResumes() async throws {
        let x = try await rig(mic: false); defer { x.m.stop(disconnect: true) }
        x.c.publish(4); try await eventually { x.m.acknowledged >= 1 }
        await x.t.setOffline(true); x.c.publish(5)
        try await eventually { x.m.connectionLost && x.m.state == .reconnecting }
        XCTAssertEqual(x.m.phase, .offline); XCTAssertEqual(x.m.limitedReason, "offline")
        try await eventually(6, "lost notice") { x.s.spoken.contains(ClientNotice.connection_lost.text(.en)) }
        x.s.finish()
        await x.t.setOffline(false); x.c.publish(6)
        try await eventually(8, "recovered") { !x.m.connectionLost && x.m.state == .live }
        try await eventually(6, "restored notice") { x.s.spoken.contains(ClientNotice.connection_restored.text(.en)) }
        XCTAssertGreaterThanOrEqual(x.m.counts.network, 1)
    }
    func testDetailRequestAndPreferencesControlRealBehaviour() async throws {
        let x = try await rig(mic: false); defer { x.m.stop(disconnect: true) }
        XCTAssertEqual(x.m.sampleInterval, 0.4)
        x.m.update { $0.alertsOn = false }
        XCTAssertEqual(x.m.sampleInterval, 1.0); XCTAssertNil(x.m.limitedReason)
        x.m.update { $0.facingAuto = false; $0.facingForward = false }
        XCTAssertFalse(x.m.facingForward)
        await x.t.queueFrame(#"{"acknowledgment":"processed","stored":false,"reason":"duplicate","detail_wanted":true}"#)
        x.c.publish(7); try await eventually { x.m.acknowledged >= 1 }
        x.c.publish(8); try await eventually(6) { x.m.counts.detail >= 1 }
        let uploads = await x.t.uploads
        XCTAssertTrue(uploads.last?.contains("name=\"camera_facing\"\r\n\r\nunknown") == true)
    }
}
