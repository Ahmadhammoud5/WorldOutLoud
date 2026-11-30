import SwiftUI

@main
struct WorldOutLoudApp: App {
    @StateObject private var live = NativeLiveModel()
    @StateObject private var configuration = AppDependencies.makeConfiguration()

    var body: some Scene {
        WindowGroup {
            LiveAppShell()
                .environmentObject(configuration)
                .environmentObject(live)
        }
    }
}
