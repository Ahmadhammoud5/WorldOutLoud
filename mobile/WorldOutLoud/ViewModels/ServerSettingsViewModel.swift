import Combine
import Foundation

/// Screen-local editor state. The shared BackendConfiguration remains the single
/// source of truth for the saved origin, health requests and revision guards.
@MainActor
final class ServerSettingsViewModel: ObservableObject {
    @Published var input = ""
    @Published private(set) var error: String?
    private let configuration: BackendConfiguration

    init(configuration: BackendConfiguration) { self.configuration = configuration }

    var canTestConnection: Bool {
        configuration.baseURL != nil && configuration.health != .checking
            && (try? BackendConfiguration.validate(input)) == configuration.baseURL
    }
    func reload() { input = configuration.baseURL?.absoluteString ?? "" }
    func save() {
        do { try configuration.save(input); reload(); error = nil }
        catch { self.error = error.localizedDescription }
    }
    func clear() { configuration.clear(); input = ""; error = nil }
    func testConnection() { error = nil; configuration.testConnection() }
    func cancelCheck() { configuration.cancelCheck() }
}
