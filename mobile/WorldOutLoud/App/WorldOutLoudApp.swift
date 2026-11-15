import SwiftUI

@main
struct WorldOutLoudApp: App {
    @StateObject private var configuration = AppDependencies.makeConfiguration()


    var body: some Scene {
        WindowGroup {
            NavigationStack {
                OpeningScreen()
            }
            .environmentObject(configuration)
        }
    }
}
