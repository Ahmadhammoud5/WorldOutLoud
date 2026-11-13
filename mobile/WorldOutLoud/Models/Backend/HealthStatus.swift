import Foundation

enum HealthState: Equatable {
    case unconfigured, configured, checking, healthy, failed(String), cancelled
    var message: String {
        switch self {
        case .unconfigured: "No server configured."
        case .configured: "Configured. Connection has not been tested."
        case .checking: "Checking server…"
        case .healthy: "Server Reachable. AI model readiness has not been checked."
        case .failed(let message): message
        case .cancelled: "Connection test cancelled."
        }
    }
}

enum HealthError: Error, LocalizedError {
    case invalidURL, server, response, unexpected, timeout, network, dns, tls
    var errorDescription: String? {
        switch self {
        case .invalidURL: "Enter an HTTPS server URL with a host and optional port only. No credentials, path, query or fragment."
        case .server: "The server returned an HTTP error. Check the backend and try again."
        case .response: "The server returned a malformed health response."
        case .unexpected: "The server did not report status ok."
        case .timeout: "Connection test timed out."
        case .dns: "The server name could not be found. Check the hostname and DNS connection."
        case .tls: "HTTPS verification failed. Ask the server administrator to check certificate trust, hostname and expiry."
        case .network: "Could not connect. Check the address, network and HTTPS certificate."
        }
    }
}
