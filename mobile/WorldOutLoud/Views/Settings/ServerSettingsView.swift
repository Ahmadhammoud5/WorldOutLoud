import SwiftUI

struct ServerSettingsView: View {
    @EnvironmentObject private var configuration: BackendConfiguration
    var body: some View { ServerSettingsContent(configuration: configuration) }
}

private struct ServerSettingsContent: View {
    @ObservedObject private var configuration: BackendConfiguration
    @StateObject private var model: ServerSettingsViewModel
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dismiss) private var dismiss
    @FocusState private var editing: Bool
    @State private var sessionID = ""
    @State private var sessionToken = ""
    @State private var sessionMessage = ""
    @State private var consent = false
    init(configuration: BackendConfiguration) {
        self.configuration = configuration
        _model = StateObject(wrappedValue: ServerSettingsViewModel(configuration: configuration))
    }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                Text("Server Settings").font(.title.bold()).accessibilityAddTraits(.isHeader)
                Text("Use your team's HTTPS backend address. Saving does not contact the server.")
                Text("Backend URL").font(.headline)
                TextField("https://your-server.example", text: $model.input, axis: .vertical)
                    .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never)
                    .autocorrectionDisabled().font(.body).textFieldStyle(.roundedBorder)
                    .lineLimit(1...3)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(minHeight: 44)
                    .accessibilityLabel("Backend URL").accessibilityIdentifier("server.url")
                    .focused($editing)
                Button("Save Configuration") {
                    editing = false
                    model.save()
                }.frame(minHeight: 44).accessibilityIdentifier("server.save")
                Text(configuration.baseURL == nil ? "Unconfigured" : "Configured: \(configuration.baseURL!.absoluteString)")
                    .accessibilityIdentifier("server.configuration")
                Button("Test Connection") { editing = false; model.testConnection() }
                    .disabled(!model.canTestConnection)
                    .frame(minHeight: 44).accessibilityIdentifier("server.test")
                if configuration.health == .checking {
                    ProgressView("Testing connection…").progressViewStyle(HealthProgressStyle())
                    Button("Cancel Connection Test") { model.cancelCheck() }
                        .frame(minHeight: 44).accessibilityIdentifier("server.cancel")
                }
                Text(configuration.health.message).accessibilityIdentifier("server.result")
                Text("Consented demo session").font(.headline)
                Toggle("Use the running camera stream for voice answers (requires fresh frames)", isOn: $configuration.useStreamEvidence)
                Toggle("Include past scenes in spoken questions", isOn: $configuration.useMemoryQuestions)
                    .disabled(!configuration.useStreamEvidence)
                Text("Current-view questions require fresh evidence. Past-scene answers identify historical evidence.")
                TextField("Session ID from operator", text: $sessionID).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .accessibilityLabel("Session ID")
                SecureField("Session token", text: $sessionToken).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .accessibilityLabel("Session token")
                Toggle("I consent to transmitting selected camera frames and questions for this 15 minute demo", isOn: $consent)
                Button("Join Demo Session") {
                    do {
                        try configuration.joinSession(id: sessionID, token: sessionToken)
                        sessionToken = ""; sessionMessage = "Session configured in memory. Press Start Streaming to send frames."
                    } catch { sessionMessage = "Save the HTTPS server and enter a valid session ID and token." }
                }.disabled(!consent)
                Button("Leave Demo Session") { configuration.leaveSession(); sessionToken = ""; consent = false; sessionMessage = "Transmission access cleared. Ask the operator to delete retained evidence." }
                Text(sessionMessage)
                if let error = model.error { Text(error).accessibilityIdentifier("server.error") }
                Button("Clear Configuration") { model.clear() }
                    .frame(minHeight: 44).accessibilityIdentifier("server.clear")
                Text("On a physical iPhone, localhost, 127.0.0.1 and ::1 refer to the phone. Use the server’s reachable HTTPS hostname. Connection tests send no image or audio. Server Reachable means HTTP liveness only, not AI readiness. Snapshots leave this phone only when you press Ask.")
            }.font(.body).foregroundStyle(.primary).buttonStyle(AccessibleActionStyle()).padding(24)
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
        .onAppear { model.reload() }
        .onDisappear { model.cancelCheck() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { model.cancelCheck() } }
    }
}
