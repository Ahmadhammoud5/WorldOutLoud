import XCTest
import UIKit
@testable import WorldOutLoud

actor NativeTestTransport: HTTPTransport {
    var requests: [URLRequest] = []
    let status: Int
    let body: Data
    init(_ body: String, status: Int = 200) { self.body = Data(body.utf8);self.status = status }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        return (body, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
    func last() -> URLRequest? { requests.last }
}
@MainActor
final class NativeIntegrationTests: XCTestCase {
    let origin = URL(string:"https://192.168.1.20:8443")!
    let session = NativeSession(id:"00000000-0000-0000-0000-000000000001", token:String(repeating:"t",count:43),expires_at:"2099-01-01T00:00:00Z",protocol:"1.0")
    func testURLRejectsCredentialsHTTPAndPaths() {
        for bad in ["http://192.168.1.20:8443","https://user:pass@host","https://host/dashboard/","https://host?token=secret","https://host/#pair=123456"] { XCTAssertThrowsError(try BackendURLValidation.validate(bad)) }
        for good in [origin.absoluteString,"https://mac.local:8443"] { XCTAssertNoThrow(try BackendURLValidation.validate(good)) }
    }
    func testCodesAreExactlySixASCIIDigits() {
        XCTAssertTrue(NativeAPI.validCode("012345"))
        for code in ["12345","1234567","１２３４５６","123 45","abcdef"] { XCTAssertFalse(NativeAPI.validCode(code)) }
    }
    func testPairRequestHasNoBrowserHeadersCookiesOrOperatorCredentials() async throws {
        let stub = NativeTestTransport(#"{"token":"abcdefghijklmnopqrstuvwxyz1234567890","expires_in":28800,"protocol":"1.0"}"#)
        let grant = try await NativeAPI(origin:origin,transport:stub).pair("012345")
        XCTAssertEqual(grant.expires_in,28800)
        let request = await stub.last()!
        XCTAssertEqual(request.url?.path,"/native/pair");XCTAssertEqual(request.httpMethod,"POST")
        XCTAssertEqual(request.value(forHTTPHeaderField:"X-WOL-Native"),"1")
        for header in ["Origin","Sec-Fetch-Site","Cookie","Authorization","X-WOL-CSRF"] { XCTAssertNil(request.value(forHTTPHeaderField:header)) }
        XCTAssertEqual(try JSONSerialization.jsonObject(with:request.httpBody!) as? [String:String],["code":"012345"])
    }
    func testInvalidCodeDoesNotSendNetworkRequest() async {
        let stub = NativeTestTransport("{}")
        do { _ = try await NativeAPI(origin:origin,transport:stub).pair("bad");XCTFail() } catch { XCTAssertEqual(error as? NativeAPIError,.invalidCode) }
        let last = await stub.last();XCTAssertNil(last)
    }
    func testMalformedGrantFails() async {
        let stub = NativeTestTransport(#"{"token":"short","expires_in":28800,"protocol":"1.0"}"#)
        do { _ = try await NativeAPI(origin:origin,transport:stub).pair("123456");XCTFail() } catch { XCTAssertEqual(error as? NativeAPIError,.invalidResponse) }
    }
    func testExpiredCodeAndRateLimitingAreTyped() async {
        for status in [401,403,429,503,504] {
            do { _ = try await NativeAPI(origin:origin,transport:NativeTestTransport("{}",status:status)).pair("123456");XCTFail() }
            catch { XCTAssertEqual(error as? NativeAPIError,.http(status)) }
        }
    }
    func testSessionRequestIncludesOnlyGrantAndExplicitConsent() async throws {
        let json = String(data:try JSONEncoder().encode(session),encoding:.utf8)!
        let stub = NativeTestTransport(json)
        _ = try await NativeAPI(origin:origin,transport:stub).start(grant:"grant-only",language:"ar")
        let r = await stub.last()!
        XCTAssertEqual(r.value(forHTTPHeaderField:"Authorization"),"Bearer grant-only")
        let body = try JSONSerialization.jsonObject(with:r.httpBody!) as! [String:Any]
        XCTAssertEqual(body["consent"] as? Bool,true);XCTAssertEqual(body["language"] as? String,"ar")
    }
    func testStopAndDisconnectRoutes() async throws {
        let stub = NativeTestTransport("",status:204);let api = NativeAPI(origin:origin,transport:stub)
        try await api.end(grant:"g");var last = await stub.last();XCTAssertEqual(last?.url?.path,"/native/session")
        try await api.end(grant:"g",disconnect:true);last = await stub.last();XCTAssertEqual(last?.url?.path,"/native/grant");XCTAssertEqual(last?.httpMethod,"DELETE")
    }
    func testFrameMultipartSequenceTimestampAndAcknowledgment() async throws {
        let stub = NativeTestTransport(#"{"sequence":7,"acknowledgment":"processed","stored":false,"reason":"duplicate","privacy":{"status":"redacted"}}"#)
        let image = CameraFrame(jpegData:Data([1,2,3]),receivedAt:Date(timeIntervalSince1970:1234),presentationTimeSeconds:1,width:4,height:4)
        let frame = StreamingFrame(sequence:7,capturedUptime:1,image:image)
        let ack = try await NativeAPI(origin:origin,transport:stub).upload(frame:frame,session:session)
        XCTAssertFalse(ack.stored)
        let r = await stub.last()!;let body = String(decoding:r.httpBody!,as:UTF8.self)
        XCTAssertTrue(body.contains("name=\"sequence\"\r\n\r\n7\r\n"));XCTAssertTrue(body.contains("1234.0"));XCTAssertTrue(body.contains("image/jpeg"))
        XCTAssertEqual(r.value(forHTTPHeaderField:"Authorization"),"Bearer \(session.token)")
    }
    func testMismatchedAcknowledgmentFails() async {
        let stub = NativeTestTransport(#"{"sequence":8,"acknowledgment":"processed","stored":true}"#)
        let frame = StreamingFrame(sequence:7,capturedUptime:1,image:CameraFrame(jpegData:Data([1]),receivedAt:Date(),presentationTimeSeconds:1,width:1,height:1))
        do { _ = try await NativeAPI(origin:origin,transport:stub).upload(frame:frame,session:session);XCTFail() } catch { XCTAssertEqual(error as? NativeAPIError,.invalidResponse) }
    }
    func testPreviewFailsClosedForMissingFailedAndInvalidPixels() throws {
        for privacy in ["failed","redacted"] {
            let ack = try JSONDecoder().decode(NativeFrameAck.self,from:Data("{\"sequence\":1,\"acknowledgment\":\"processed\",\"stored\":false,\"privacy\":{\"status\":\"\(privacy)\"},\"preview\":\"bm90LWEtanBlZw==\"}".utf8))
            XCTAssertNil(NativePreview.decode(ack))
        }
        let image = UIGraphicsImageRenderer(size:CGSize(width:4,height:4)).image { $0.cgContext.setFillColor(UIColor.gray.cgColor);$0.fill(CGRect(x:0,y:0,width:4,height:4)) }
        let encoded = image.jpegData(compressionQuality:0.7)!.base64EncodedString()
        for (status,expected) in [("redacted",true),("failed",false)] {
            let ack = NativeFrameAck(sequence:1,acknowledgment:"processed",stored:false,reason:nil,current_ready:true,privacy:NativePrivacy(status:status,regions:0),preview:encoded,id:nil)
            XCTAssertEqual(NativePreview.decode(ack) != nil,expected)
        }
    }
    func testStreamQuestionNeverSendsSnapshotAndSupportsNullableModels() async throws {
        let stub = NativeTestTransport(#"{"question":"What did I read?","answer":"Nothing recorded.","language":"ar","evidence_mode":"historical","evidence_source":"stored","frame_id":12,"sampled_at":null,"total_seconds":1,"transcription_seconds":0.2,"answering_seconds":0,"vision_model":null,"speech_model":"base"}"#)
        let answer = try await NativeAPI(origin:origin,transport:stub).ask(audio:Data([1,2]),session:session,language:"ar",mode:"historical",frameID:12)
        XCTAssertTrue(answer.valid);XCTAssertNil(answer.vision_model)
        let r = await stub.last()!;let body=String(decoding:r.httpBody!,as:UTF8.self)
        XCTAssertTrue(body.contains("name=\"audio\""));XCTAssertFalse(body.contains("name=\"image\""));XCTAssertTrue(body.contains("historical"));XCTAssertTrue(body.contains("audio/mp4"))
    }
    func testModelCannotStartOrRecordWithoutPairAndConsent() {
        let model = NativeLiveModel(transport:NativeTestTransport("{}"))
        model.start();XCTAssertEqual(model.state,.disconnected);XCTAssertFalse(model.canRecord)
        model.record();XCTAssertNil(model.voice.recording)
        model.stop();XCTAssertFalse(model.consent);XCTAssertNil(model.preview)
    }
    func testInvalidOriginDoesNotConnect() {
        let model=NativeLiveModel(transport:NativeTestTransport("{}"));model.address="http://bad";model.check()
        XCTAssertEqual(model.state,.error);XCTAssertFalse(model.isPaired)
    }
    func testDateParsesBothBackendTimestampForms() {
        XCTAssertNotNil(NativeAPI.date("2026-11-25T12:00:00Z"));XCTAssertNotNil(NativeAPI.date("2026-11-25T12:00:00.123Z"));XCTAssertNil(NativeAPI.date("wrong"))
    }
}
