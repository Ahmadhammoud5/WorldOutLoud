import Foundation

protocol HTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, URLResponse)
}

struct SessionHTTPTransport: HTTPTransport {
    let credentials: StreamingCredentials
    let underlying: any HTTPTransport
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        guard request.url?.scheme == credentials.origin.scheme,
              request.url?.host == credentials.origin.host,
              request.url?.port == credentials.origin.port else { throw FrameStreamingError.connection }
        var scoped = request
        scoped.setValue("Bearer \(credentials.token)", forHTTPHeaderField: "Authorization")
        scoped.setValue(credentials.sessionID, forHTTPHeaderField: "X-WOL-Session")
        if request.url?.path == "/assistant/ask" {
            scoped.url = credentials.origin.appendingPathComponent("sessions/\(credentials.sessionID)/assistant/ask")
        }
        return try await underlying.send(scoped)
    }
}

private final class NoSnapshotRedirects: NSObject, URLSessionTaskDelegate, Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil) // Never forward a snapshot to a redirected destination.
    }
}

struct URLSessionTransport: HTTPTransport {
    let session: URLSession
    init(session: URLSession? = nil) {
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.timeoutIntervalForRequest = 300
        config.timeoutIntervalForResource = 300
        self.session = session ?? URLSession(configuration: config, delegate: NoSnapshotRedirects(), delegateQueue: nil)
    }
    func send(_ request: URLRequest) async throws -> (Data, URLResponse) {
        try await session.data(for: request)
    }
}
