import Foundation

protocol BackendURLStore: AnyObject {
    var savedURL: String? { get set }
}
final class DefaultsBackendURLStore: BackendURLStore {
    private let defaults: UserDefaults
    init(_ defaults: UserDefaults = .standard) { self.defaults = defaults }
    var savedURL: String? {
        get { defaults.string(forKey: "backendBaseURL") }
        set { if let newValue { defaults.set(newValue, forKey: "backendBaseURL") }
              else { defaults.removeObject(forKey: "backendBaseURL") } }
    }
}
final class MemoryBackendURLStore: BackendURLStore { var savedURL: String? }
