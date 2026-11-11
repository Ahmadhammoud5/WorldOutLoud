import SwiftUI

@main
struct WorldOutLoudApp: App {
    @StateObject private var configuration = makeConfiguration()


    var body: some Scene {
        WindowGroup {
            NavigationStack {
                OpeningScreen()
            }
            .environmentObject(configuration)
        }
    }
}

@MainActor
private func makeConfiguration() -> BackendConfiguration {
    #if DEBUG && targetEnvironment(simulator)
    let args = ProcessInfo.processInfo.arguments
    if let index = args.firstIndex(of: "--server-test"), args.indices.contains(index + 1) {
        return BackendConfiguration(store: MemoryBackendURLStore(), transport: SettingsTestTransport(mode: args[index + 1]))
    }
    #endif
    return BackendConfiguration()
}
#if DEBUG && targetEnvironment(simulator)
private struct SettingsTestTransport: HTTPTransport {
    let mode: String
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        try await Task.sleep(for: .seconds(mode == "loading" ? 30 : 1))
        let status = mode == "error" ? 503 : 200
        let body = request.url!.path == "/health" ? #"{"status":"ok"}"# : #"{"answer":"Mock configured answer","model":"mock"}"#
        return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
}
#endif
