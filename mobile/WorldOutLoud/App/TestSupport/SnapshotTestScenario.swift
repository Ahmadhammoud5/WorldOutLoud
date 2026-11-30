#if DEBUG && targetEnvironment(simulator)
import CoreImage
import Foundation

/// Explicit UI-test presentation seam. Absent from device and Release builds;
/// never substitutes a fixture for camera evidence in normal application use.
struct SnapshotTestScenario {
    let name: String
    static var current: Self? {
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "--snapshot-test"), args.indices.contains(index + 1),
              ["success", "error", "timeout", "loading"].contains(args[index + 1]) else { return nil }
        return Self(name: args[index + 1])
    }
    var frame: CameraFrame? {
        guard let space = CGColorSpace(name: CGColorSpace.sRGB),
              let data = CIContext().jpegRepresentation(
                of: CIImage(color: CIColor(red: 1, green: 0, blue: 0)).cropped(to: CGRect(x: 0, y: 0, width: 16, height: 16)),
                colorSpace: space, options: [:]) else { return nil }
        return CameraFrame(jpegData: data, receivedAt: Date(), presentationTimeSeconds: 0, width: 16, height: 16)
    }
    var client: AskAPIClient {
        AskAPIClient(baseURL: URL(string: "https://snapshot.invalid"), transport: MockTransport(name: name))
    }
    private struct MockTransport: HTTPTransport {
        let name: String
        func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
            try await Task.sleep(for: .seconds(name == "loading" ? 30 : 1))
            if name == "timeout" { throw URLError(.timedOut) }
            let status = name == "error" ? 503 : 200
            let json = name == "error" ? #"{"detail":"Test backend unavailable."}"#
                : #"{"answer":"Mock answer: a red test square.","model":"mock-vision"}"#
            return (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
    }
}
#endif
