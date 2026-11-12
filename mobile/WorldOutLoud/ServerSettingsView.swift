import SwiftUI

struct ServerSettingsView: View {
    @EnvironmentObject private var configuration: BackendConfiguration
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dismiss) private var dismiss
    @State private var input = ""
    @State private var error: String?
    @FocusState private var editing: Bool
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                Text("Server Settings").font(.title.bold()).accessibilityAddTraits(.isHeader)
                Text("Use your team's HTTPS backend address. Saving does not contact the server.")
                Text("Backend URL").font(.headline)
                TextField("https://your-server.example", text: $input, axis: .vertical)
                    .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never)
                    .autocorrectionDisabled().font(.body).textFieldStyle(.roundedBorder)
                    .lineLimit(1...3)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(minHeight: 44)
                    .accessibilityLabel("Backend URL").accessibilityIdentifier("server.url")
                    .focused($editing)
                Button("Save Configuration") {
                    editing = false
                    do { try configuration.save(input); input = configuration.baseURL?.absoluteString ?? ""; error = nil }
                    catch { self.error = error.localizedDescription }
                }.frame(minHeight: 44).accessibilityIdentifier("server.save")
                Text(configuration.baseURL == nil ? "Unconfigured" : "Configured: \(configuration.baseURL!.absoluteString)")
                    .accessibilityIdentifier("server.configuration")
                Button("Test Connection") { editing = false; error = nil; configuration.testConnection() }
                    .disabled(configuration.baseURL == nil || configuration.health == .checking
                              || (try? BackendConfiguration.validate(input)) != configuration.baseURL)
                    .frame(minHeight: 44).accessibilityIdentifier("server.test")
                if configuration.health == .checking {
                    ProgressView("Testing connection…").progressViewStyle(HealthProgressStyle())
                    Button("Cancel Connection Test") { configuration.cancelCheck() }
                        .frame(minHeight: 44).accessibilityIdentifier("server.cancel")
                }
                Text(configuration.health.message).accessibilityIdentifier("server.result")
                if let error { Text(error).accessibilityIdentifier("server.error") }
                Button("Clear Configuration") { configuration.clear(); input = ""; error = nil }
                    .frame(minHeight: 44).accessibilityIdentifier("server.clear")
                Text("On a physical iPhone, localhost, 127.0.0.1 and ::1 refer to the phone. Use the server’s reachable HTTPS hostname. Connection tests send no image or audio. Server Reachable means HTTP liveness only, not AI readiness. Snapshots leave this phone only when you press Ask.")
            }.font(.body).foregroundStyle(.primary).buttonStyle(ServerActionStyle()).padding(24)
        }
        .background(Color(uiColor: .systemBackground))
        .toolbar(.hidden, for: .navigationBar)
        .safeAreaInset(edge: .top) {
            HStack {
                Button("Back") { dismiss() }.font(.body).foregroundStyle(.primary)
                    .buttonStyle(.plain).frame(minWidth: 44, minHeight: 44)
                    .accessibilityIdentifier("server.back")
                Spacer()
            }.padding(.horizontal, 24).background(Color(uiColor: .systemBackground))
        }
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { input = configuration.baseURL?.absoluteString ?? "" }
        .onDisappear { configuration.cancelCheck() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { configuration.cancelCheck() } }
    }
}

private struct ServerActionStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .foregroundStyle(Color(uiColor: .systemBackground))
            .padding(.horizontal, 16).padding(.vertical, 12)
            .frame(minHeight: 44)
            .background(Color(uiColor: .label), in: RoundedRectangle(cornerRadius: 12))
    }
}

// Indeterminate progress with a fully opaque icon/label instead of the circular
// spinner's fading spokes. It conveys pending work without inventing a percent.
private struct HealthProgressStyle: ProgressViewStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "arrow.triangle.2.circlepath").accessibilityHidden(true)
            configuration.label
        }.foregroundStyle(Color(uiColor: .label))
    }
}
