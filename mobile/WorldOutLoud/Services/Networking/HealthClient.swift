import Foundation

struct HealthClient: Sendable {
    let transport: any HTTPTransport
    func check(baseURL: URL) async throws {
        var request = URLRequest(url: baseURL.appendingPathComponent("health"))
        request.httpMethod = "GET"
        request.timeoutInterval = 10
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        try Task.checkCancellation()
        let result: (Data, URLResponse)
        do { result = try await transport.send(request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError {
            if error.code == .cancelled { throw CancellationError() }
            switch error.code {
            case .timedOut: throw HealthError.timeout
            case .cannotFindHost, .dnsLookupFailed: throw HealthError.dns
            case .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
                 .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid,
                 .clientCertificateRejected, .clientCertificateRequired, .appTransportSecurityRequiresSecureConnection:
                throw HealthError.tls
            default: throw HealthError.network
            }
        } catch { throw HealthError.network }
        try Task.checkCancellation()
        guard let response = result.1 as? HTTPURLResponse else { throw HealthError.response }
        guard response.statusCode == 200 else { throw HealthError.server }
        struct Reply: Decodable { let status: String }
        guard let reply = try? JSONDecoder().decode(Reply.self, from: result.0) else { throw HealthError.response }
        guard reply.status == "ok" else { throw HealthError.unexpected }
    }
}
