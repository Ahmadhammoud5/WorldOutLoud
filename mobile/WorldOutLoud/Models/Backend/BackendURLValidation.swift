import Foundation
import Darwin

enum BackendURLValidation {
    nonisolated static func validate(_ text: String) throws -> URL {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.hasSuffix(":"), !text.contains("\\"), !text.contains("%"), !text.contains(where: { $0.isWhitespace }),
              var parts = URLComponents(string: text), parts.scheme?.lowercased() == "https",
              let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              parts.port == nil || (1...65535).contains(parts.port!) else { throw HealthError.invalidURL }
        guard host.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || ".-:[]".contains($0)) }),
              !host.hasPrefix("."), !host.hasSuffix("."), !host.contains("..") else { throw HealthError.invalidURL }
        if host.contains(":") {
            var address = in6_addr()
            let literal = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
            guard inet_pton(AF_INET6, literal, &address) == 1 else { throw HealthError.invalidURL }
        } else {
            guard host.count <= 253, host.split(separator: ".").allSatisfy({ label in
                label.count <= 63 && label.first?.isLetterOrNumber == true && label.last?.isLetterOrNumber == true
            }) else { throw HealthError.invalidURL }
        }
        parts.scheme = "https"
        parts.host = host.lowercased()
        parts.path = ""
        if parts.port == 443 { parts.port = nil }
        guard let url = parts.url else { throw HealthError.invalidURL }
        return url
    }
}

private extension Character {
    var isLetterOrNumber: Bool { isLetter || isNumber }
}
