@preconcurrency import AVFoundation
import XCTest
@testable import WorldOutLoud

@MainActor private struct FlowMic: MicrophoneAccess {
    var permission: MicrophonePermission { .granted }
    func request() async -> Bool { true }
}
@MainActor private struct FlowCameraAccess: CameraAccess {
    var authorization: AVAuthorizationStatus { .authorized }
    func requestPermission() async -> Bool { true }
}
private final class FlowCamera: CameraSessionControlling, @unchecked Sendable {
    let session = AVCaptureSession()
    private let lock=NSLock()
    private var sample: StreamingFrame?
    var latestFrame: CameraFrame? { latestStreamingFrame?.image }
    var latestStreamingFrame: StreamingFrame? { lock.withLock { sample } }
    func publish(_ n: UInt64) {
        lock.withLock { sample=StreamingFrame(sequence:n,capturedUptime:ProcessInfo.processInfo.systemUptime,image:CameraFrame(jpegData:Data([0xff,0xd8,0xff,0xd9]),receivedAt:Date(),presentationTimeSeconds:1,width:32,height:24)) }
    }
    func start(report: @escaping @Sendable (CameraStatus)->Void) { report(.running) }
    func stop() { lock.withLock { sample=nil } }
}
private actor FlowTransport: HTTPTransport {
    var activeUploads=0;var maximumUploads=0;var sequences:[UInt64]=[];var deletes=0
    var asks=0;var sessionCreates=0;var askDelay:Duration = .zero
    func delayAnswers(_ value: Duration) { askDelay=value }
    var failAuthorization=false
    func expire() { failAuthorization=true }
    var grantRevoked=false
    func revokeGrant() { grantRevoked=true }
    func send(_ r: URLRequest) async throws -> (Data,URLResponse) {
        let path=r.url!.path;var status=200;var body="{}"
        if path=="/health" { body = #"{"status":"ok"}"# }
        else if path=="/native/pair" { body = #"{"token":"abcdefghijklmnopqrstuvwxyz1234567890","expires_in":28800,"protocol":"1.0"}"# }
        else if grantRevoked && path.hasPrefix("/native/") { status=401;body=#"{"detail":"Device pairing expired."}"# }
        else if r.httpMethod=="DELETE" { deletes += 1;status=204;body="" }
        else if path=="/native/session" { sessionCreates += 1;status=201;body = #"{"id":"00000000-0000-0000-0000-000000000001","token":"abcdefghijklmnopqrstuvwxyz1234567890","expires_at":"2099-01-01T00:00:00Z","protocol":"1.0"}"# }
        else if failAuthorization { status=401 }
        else if path.hasSuffix("/assistant/ask") {
            asks += 1;try await Task.sleep(for:askDelay)
            body = #"{"question":"What is in front of me?","answer":"A desk with a laptop.","language":"en","evidence_mode":"current","evidence_source":"live","frame_id":null,"sampled_at":null,"total_seconds":1,"transcription_seconds":0.2,"answering_seconds":0.5,"vision_model":null,"speech_model":"base"}"#
        }
        else if path.hasSuffix("/frames") && r.httpMethod=="POST" {
            activeUploads += 1;maximumUploads=max(maximumUploads,activeUploads)
            defer { activeUploads -= 1 }
            let text=String(decoding:r.httpBody!,as:UTF8.self)
            let start=text.range(of:"name=\"sequence\"\r\n\r\n")!.upperBound
            let n=UInt64(text[start...].prefix(while:{$0.isNumber}))!
            sequences.append(n)
            try await Task.sleep(for:.milliseconds(600))
            body="{\"sequence\":\(n),\"acknowledgment\":\"processed\",\"stored\":false,\"reason\":\"duplicate\",\"privacy\":{\"status\":\"failed\"},\"preview\":null}"
        } else if path.hasSuffix("runtime") { body = #"{"qwen_loaded":false,"qwen_gpu_fraction":null,"whisper":{"model":"base","device":"cpu"}}"# }
        else { body = #"{"expires_at":"2099-01-01T00:00:00Z","detector":"fixture","ocr_enabled":true,"model_readiness":"unknown"}"# }
        return(Data(body.utf8),HTTPURLResponse(url:r.url!,statusCode:status,httpVersion:nil,headerFields:nil)!)
    }
}
@MainActor final class NativeFlowTests: XCTestCase {
    private func eventually(_ condition: @MainActor ()->Bool) async throws {
        for _ in 0..<150 { if condition() { return };try await Task.sleep(for:.milliseconds(20)) };XCTFail("Expected state did not arrive")
    }
    private func paired(_ t: FlowTransport,_ c: FlowCamera) async throws -> NativeLiveModel {
        let camera=CameraManager(access:FlowCameraAccess(),controller:c,isSimulator:false)
        let m=NativeLiveModel(transport:t,microphone:FlowMic(),cameraFactory:{_ in camera})
        m.address="https://192.168.1.20:8443";m.check();try await eventually { m.state == .ready }
        m.code="123456";m.pair();try await eventually { m.isPaired };return m
    }
    private func start(_ t: FlowTransport,_ c: FlowCamera) async throws -> NativeLiveModel {
        let m=try await paired(t,c)
        m.consent=true;m.start();try await eventually { m.state == .live };return m
    }
    func testNativePumpHasOneUploadInFlightAndSkipsBacklog() async throws {
        let t=FlowTransport(),c=FlowCamera();let m=try await start(t,c)
        defer { m.stop(disconnect:true) }
        c.publish(1)
        for _ in 0..<100 { if await t.sequences == [1] { break };try await Task.sleep(for:.milliseconds(20)) }
        c.publish(2);c.publish(3)
        try await Task.sleep(for:.milliseconds(1300))
        let maximum=await t.maximumUploads;let sent=await t.sequences
        XCTAssertEqual(maximum,1);XCTAssertEqual(sent,[1,3]);XCTAssertNil(m.preview)
        XCTAssertTrue(m.privacyStatus.contains("hidden"));XCTAssertGreaterThanOrEqual(m.dropped,1)
    }
    func testStopClearsConsentMediaAndDeletesOwnedSession() async throws {
        let t=FlowTransport(),c=FlowCamera();let m=try await start(t,c)
        c.publish(1);m.stop();try await eventually { !m.cleanupPending }
        XCTAssertEqual(m.state,.stopped);XCTAssertFalse(m.consent);XCTAssertNil(m.preview);XCTAssertNil(m.answer)
        let deleted=await t.deletes;XCTAssertEqual(deleted,1)
    }
    /// Web parity: an unauthorized/expired session is replaced once while Live is wanted (prior evidence deleted);
    /// a second failure within 30 s stops capture and requires explicit consent again.
    func testSessionExpirationRenewsOnceThenRequiresExplicitConsent() async throws {
        let t=FlowTransport(),c=FlowCamera();let m=try await start(t,c)
        await t.expire();c.publish(1);try await eventually { m.state == .expired }
        let creates=await t.sessionCreates;XCTAssertEqual(creates,2)
        XCTAssertFalse(m.consent);XCTAssertFalse(m.canRecord);XCTAssertNil(m.preview)
        m.stop(disconnect:true)
    }
    func testRevokedGrantAtStartStopsCameraAndRequiresRePairing() async throws {
        let t=FlowTransport(),c=FlowCamera();let m=try await paired(t,c)
        await t.revokeGrant();c.publish(1)
        m.consent=true;m.start()
        try await eventually { m.state == .expired && !m.cleanupPending }
        XCTAssertFalse(m.isPaired);XCTAssertFalse(m.consent);XCTAssertFalse(m.isLive)
        XCTAssertNil(c.latestStreamingFrame);XCTAssertNil(m.preview)
    }
}

// MARK: - Automatic conversation and the microphone switch (fixtures: no real microphone, speech or AI)

@MainActor private final class CountingMic: MicrophoneAccess {
    var grant=true;var requests=0
    var permission: MicrophonePermission { grant ? .granted : .denied }
    func request() async -> Bool { requests += 1;return grant }
}
private actor FakeRecorder: AudioRecording {
    var starts=0,stops=0,active=false,power:Float = -50
    let url=FileManager.default.temporaryDirectory.appendingPathComponent("native-vad-\(UUID()).m4a")
    func set(_ value: Float) { power=value }
    var fileExists: Bool { FileManager.default.fileExists(atPath:url.path) }
    func start(events: @escaping @Sendable (RecordingEvent)->Void) throws {
        starts += 1;active=true;try Data("fixture audio, never a real recording".utf8).write(to:url)
    }
    func progress() -> RecordingProgress { RecordingProgress(duration:1,sizeBytes:64,averagePower:active ? power : nil) }
    func stop() throws -> VoiceRecording { stops += 1;active=false;return VoiceRecording(fileURL:url,duration:1,sizeBytes:64,mimeType:"audio/mp4") }
    func cancel() throws { active=false;try? FileManager.default.removeItem(at:url) }
}
@MainActor private final class FakeSpeech: AnswerSpeechDriving {
    var spoken:[String]=[];private var done:(@MainActor (SpeechEvent)->Void)?
    func speak(_ text: String, language: AnswerLanguage, completion: @escaping @MainActor (SpeechEvent)->Void) throws { spoken.append(text);done=completion }
    func stop() { done=nil }
    func finish() { let d=done;done=nil;d?(.finished) }
}

@MainActor final class NativeConversationTests: XCTestCase {
    private let fast = NativeVoiceActivity.Options(calibration:0.4,start:0.2,endSilence:0.6,minSpeech:0.4,maxUtterance:25,idleRecycle:12)
    override func setUp() { UserDefaults.standard.removeObject(forKey:"nativeMicEnabled") }
    override func tearDown() { UserDefaults.standard.removeObject(forKey:"nativeMicEnabled") }
    private func eventually(_ timeout: Double = 6, _ condition: @MainActor ()->Bool) async throws {
        let end=Date().addingTimeInterval(timeout)
        while Date()<end { if condition() { return };try await Task.sleep(for:.milliseconds(40)) }
        XCTFail("Expected state did not arrive")
    }
    private func eventuallyAsync(_ condition: () async -> Bool) async throws {
        for _ in 0..<150 { if await condition() { return };try await Task.sleep(for:.milliseconds(40)) };XCTFail("Expected state did not arrive")
    }
    private struct Rig { let m: NativeLiveModel;let t: FlowTransport;let c: FlowCamera;let r: FakeRecorder;let s: FakeSpeech;let mic: CountingMic }
    private func rig(micOn: Bool = true, grant: Bool = true, options: NativeVoiceActivity.Options? = nil) async throws -> Rig {
        let t=FlowTransport(),c=FlowCamera(),r=FakeRecorder(),s=FakeSpeech(),mic=CountingMic();mic.grant=grant
        let camera=CameraManager(access:FlowCameraAccess(),controller:c,isSimulator:false)
        let m=NativeLiveModel(transport:t,voice:VoiceRecordingModel(access:mic,driver:r),speech:AnswerSpeechService(driver:s),
                              microphone:mic,cameraFactory:{_ in camera},voiceActivity:options ?? fast)
        if !micOn { m.setMicrophone(false) }
        m.address="https://192.168.1.20:8443";m.check();try await eventually { m.state == .ready }
        m.code="123456";m.pair();try await eventually { m.isPaired }
        m.consent=true;m.start();try await eventually { m.state == .live }
        return Rig(m:m,t:t,c:c,r:r,s:s,mic:mic)
    }
    /// The one-time "I'm listening" notice plays first (half-duplex), then the microphone opens.
    private func listening(_ x: Rig) async throws {
        try await eventually { x.s.spoken.first == NativeLiveModel.readyText("en") };x.s.finish()
        try await eventuallyAsync { await x.r.active };try await eventually { x.m.micStatus == .listening }
        try await Task.sleep(for:.milliseconds(500))              // calibrate on room noise
    }
    private func streams(_ x: Rig) async throws {
        let before=await x.t.sequences.count;x.c.publish(UInt64(before+100))
        try await eventuallyAsync { await x.t.sequences.count > before }
    }

    func testHandsFreeAsksAfterSilenceSpeaksAnswerThenResumesListening() async throws {
        let x=try await rig();defer { x.m.stop(disconnect:true) }
        XCTAssertTrue(x.m.handsFree)
        try await listening(x)
        let asked=await x.t.asks;XCTAssertEqual(asked,0)           // background noise never reaches Whisper
        await x.r.set(-10);try await eventually { x.m.hearing && x.m.micStatus == .hearing }
        try await Task.sleep(for:.milliseconds(600));await x.r.set(-50)
        try await eventuallyAsync { await x.t.asks == 1 }
        try await eventually { x.m.answer?.answer == "A desk with a laptop." && x.s.spoken.last == "A desk with a laptop." }
        XCTAssertEqual(x.m.micStatus,.speaking)
        let starts=await x.r.starts
        try await Task.sleep(for:.milliseconds(600))
        let duringSpeech=await x.r.starts;XCTAssertEqual(duringSpeech,starts) // never records its own answer
        x.s.finish()
        try await eventuallyAsync { await x.r.starts == starts+1 }; try await eventually { x.m.micStatus == .listening }
        let creates=await x.t.sessionCreates;XCTAssertEqual(creates,1)
        x.m.stop();try await eventuallyAsync { await !x.r.active }
    }
    func testShortSoundIsDiscardedWithoutUpload() async throws {
        var shortSounds=fast;shortSounds.minSpeech=1.5                      // real-time ticks: keep the sound clearly below the minimum
        let x=try await rig(options:shortSounds);defer { x.m.stop(disconnect:true) }
        try await listening(x)
        await x.r.set(-10);try await eventually { x.m.hearing };await x.r.set(-50)
        try await eventually { x.m.message.contains("very short sound") }
        try await Task.sleep(for:.milliseconds(300))
        let asked=await x.t.asks;XCTAssertEqual(asked,0)
    }
    func testMicrophoneOffMidQuestionDiscardsAudioReleasesDeviceAndKeepsCamera() async throws {
        let x=try await rig();defer { x.m.stop(disconnect:true) }
        try await listening(x)
        await x.r.set(-10);try await eventually { x.m.hearing }
        x.m.setMicrophone(false)
        XCTAssertEqual(x.m.micStatus,.off);XCTAssertFalse(x.m.hearing)
        try await eventuallyAsync { await !x.r.active };let file=await x.r.fileExists;XCTAssertFalse(file)
        await x.r.set(-50);try await Task.sleep(for:.milliseconds(900))
        let asked=await x.t.asks,starts=await x.r.starts;XCTAssertEqual(asked,0)
        try await streams(x)                                          // camera keeps streaming
        let restarted=await x.r.starts;XCTAssertEqual(restarted,starts)   // listening never restarts by itself
        XCTAssertEqual(x.m.state,.live)
        x.m.setMicrophone(true)
        try await eventuallyAsync { await x.r.starts > starts }
        let creates=await x.t.sessionCreates;XCTAssertEqual(creates,1)  // same session, no re-pairing
    }
    func testMicrophoneOffWhileProcessingLetsAnswerFinishButNeverResumes() async throws {
        let x=try await rig();defer { x.m.stop(disconnect:true) }
        await x.t.delayAnswers(.milliseconds(700))
        try await listening(x)
        await x.r.set(-10);try await eventually { x.m.hearing };try await Task.sleep(for:.milliseconds(600));await x.r.set(-50)
        try await eventually { x.m.processing }
        x.m.setMicrophone(false)
        try await eventually { x.m.answer != nil }
        // Speaker output is separate from the microphone; playback starts once the arbiter has the audio session.
        try await eventually { x.s.spoken.last == "A desk with a laptop." }
        let starts=await x.r.starts;x.s.finish()
        try await Task.sleep(for:.milliseconds(900))
        let after=await x.r.starts,active=await x.r.active;XCTAssertEqual(after,starts);XCTAssertFalse(active)
        XCTAssertEqual(x.m.micStatus,.off)
    }
    func testMicrophoneOffDuringSpeechPreventsRestart() async throws {
        let x=try await rig();defer { x.m.stop(disconnect:true) }
        try await listening(x)
        await x.r.set(-10);try await eventually { x.m.hearing };try await Task.sleep(for:.milliseconds(600));await x.r.set(-50)
        try await eventually { x.m.micStatus == .speaking }
        x.m.setMicrophone(false);let starts=await x.r.starts;x.s.finish()
        try await Task.sleep(for:.milliseconds(900))
        let after=await x.r.starts;XCTAssertEqual(after,starts)
    }
    func testRapidTogglingKeepsOneRecorderAndOneSession() async throws {
        let x=try await rig();defer { x.m.stop(disconnect:true) }
        try await listening(x)
        for _ in 0..<7 { x.m.setMicrophone(!x.m.micEnabled) }          // ends off
        XCTAssertFalse(x.m.micEnabled);try await eventuallyAsync { await !x.r.active }
        x.m.setMicrophone(true);try await eventuallyAsync { await x.r.active }
        let starts=await x.r.starts,stops=await x.r.stops
        try await Task.sleep(for:.milliseconds(600))
        let later=await x.r.starts;XCTAssertEqual(later,starts);XCTAssertEqual(stops,0)  // one recording, not a stream of restarts
        let creates=await x.t.sessionCreates,asked=await x.t.asks;XCTAssertEqual(creates,1);XCTAssertEqual(asked,0)
    }
    func testCameraOnlyLiveNeverRequestsMicrophone() async throws {
        let x=try await rig(micOn:false);defer { x.m.stop(disconnect:true) }
        XCTAssertEqual(x.mic.requests,0);XCTAssertEqual(x.m.micStatus,.off)
        try await streams(x)
        try await Task.sleep(for:.milliseconds(500))
        let starts=await x.r.starts;XCTAssertEqual(starts,0);XCTAssertTrue(x.s.spoken.isEmpty)
        x.m.setMicrophone(true)                                          // explicit enable asks then
        try await eventually { x.mic.requests == 1 }
    }
    func testDeniedMicrophoneStillStreamsCamera() async throws {
        let x=try await rig(grant:false);defer { x.m.stop(disconnect:true) }
        XCTAssertEqual(x.m.state,.live);XCTAssertEqual(x.m.micStatus,.denied)
        XCTAssertTrue(x.m.message.contains("Microphone permission denied"))
        try await streams(x)
        let starts=await x.r.starts;XCTAssertEqual(starts,0)
    }
    func testStopLiveReleasesMicrophoneAndSpeech() async throws {
        let x=try await rig();try await listening(x)
        x.m.stop()
        try await eventuallyAsync { await !x.r.active }
        XCTAssertEqual(x.m.state,.stopped);XCTAssertFalse(x.m.hearing);XCTAssertFalse(x.m.speech.isSpeaking)
        try await Task.sleep(for:.milliseconds(500))
        let starts=await x.r.starts;XCTAssertEqual(starts,1)
    }
}

final class NativeVoiceActivityTests: XCTestCase {
    private func run(_ v: inout NativeVoiceActivity, _ power: Float, _ seconds: Double) -> [NativeVoiceActivity.Event] {
        (0..<Int((seconds/0.2).rounded())).map { _ in v.process(power: power, interval: 0.2) }.filter { $0 != .none }
    }
    func testCalibratesThenDetectsSpeechAndEndsAfterSilence() {
        var v=NativeVoiceActivity()
        XCTAssertEqual(run(&v,-50,0.6),[])                                // calibration never triggers
        XCTAssertEqual(run(&v,-10,0.8),[.start])
        XCTAssertEqual(run(&v,-50,1.0),[.pause,.end])                     // first pause lets the server pre-encode the view
    }
    func testEveryPauseAfterRenewedSpeechIsReported() {
        // "Hey, … what is in front of me?": the last pause (the real end) must reach the server too, so the view it
        // pre-encodes is still fresh when the question arrives (web voiceActivity.ts re-arms the same way).
        var v=NativeVoiceActivity();_=run(&v,-50,0.6)
        XCTAssertEqual(run(&v,-10,0.6),[.start])
        XCTAssertEqual(run(&v,-50,0.6),[.pause])                          // inner pause, utterance continues
        XCTAssertEqual(run(&v,-10,0.8),[])
        XCTAssertEqual(run(&v,-50,1.0),[.pause,.end])                     // re-armed: the final pause is reported
    }
    func testShortSoundIsDiscarded() {
        var v=NativeVoiceActivity();_=run(&v,-50,0.6)
        XCTAssertEqual(run(&v,-10,0.2)+run(&v,-50,1.0),[.start,.discard])
    }
    func testQuietRoomRecyclesWithoutStarting() {
        var v=NativeVoiceActivity();XCTAssertEqual(run(&v,-50,12.2),[.recycle])
    }
    func testLongUtteranceIsCappedAndSubmitted() {
        var v=NativeVoiceActivity();_=run(&v,-50,0.6)
        let events=run(&v,-10,25.4);XCTAssertEqual(Array(events.prefix(2)),[.start,.end])   // continued speech then starts anew
    }
    func testThresholdAdaptsToNoisyRoom() {
        var v=NativeVoiceActivity();_=run(&v,-20,0.6)                   // loud background
        XCTAssertEqual(run(&v,-19,1.0),[])                                // same level is not speech
    }
}
