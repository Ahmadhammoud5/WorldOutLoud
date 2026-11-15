import XCTest
@testable import WorldOutLoud

@MainActor
final class ServerSettingsViewModelTests: XCTestCase {
    func testTestingRequiresSavedMatchingOrigin() throws {
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        let model = ServerSettingsViewModel(configuration: configuration)
        model.input = "https://backend.example/"
        XCTAssertFalse(model.canTestConnection)
        model.save()
        XCTAssertEqual(configuration.baseURL?.absoluteString, "https://backend.example")
        XCTAssertEqual(model.input, "https://backend.example")
        XCTAssertTrue(model.canTestConnection)
        model.input = "https://other.example"
        XCTAssertFalse(model.canTestConnection)
        XCTAssertEqual(configuration.baseURL?.host, "backend.example")
        model.input = "HTTPS://BACKEND.EXAMPLE:443/"
        XCTAssertTrue(model.canTestConnection)
    }

    func testInvalidSaveKeepsConfigurationAndValidSaveClearsError() throws {
        let configuration = BackendConfiguration(store: MemoryBackendURLStore())
        try configuration.save("https://backend.example")
        let revision = configuration.revision
        let model = ServerSettingsViewModel(configuration: configuration)
        model.input = "http://invalid.example"
        model.save()
        XCTAssertNotNil(model.error)
        XCTAssertEqual(configuration.baseURL?.host, "backend.example")
        XCTAssertEqual(configuration.revision, revision)
        model.input = "https://other.example"
        model.save()
        XCTAssertNil(model.error)
        XCTAssertEqual(configuration.baseURL?.host, "other.example")
        XCTAssertNotEqual(configuration.revision, revision)
    }

    func testReloadAndClearKeepEditorAndStoreConsistent() throws {
        let store = MemoryBackendURLStore()
        let configuration = BackendConfiguration(store: store)
        try configuration.save("https://backend.example")
        let model = ServerSettingsViewModel(configuration: configuration)
        model.reload()
        XCTAssertEqual(model.input, store.savedURL)
        model.input = "invalid"
        model.save()
        XCTAssertNotNil(model.error)
        model.clear()
        XCTAssertNil(store.savedURL)
        XCTAssertNil(configuration.baseURL)
        XCTAssertEqual(configuration.health, .unconfigured)
        XCTAssertEqual(model.input, "")
        XCTAssertNil(model.error)
        XCTAssertFalse(model.canTestConnection)
    }
}
