import SwiftUI

struct ServerSettingsView: View {
  @EnvironmentObject private var configuration: BackendConfiguration
  var body: some View { ServerSettingsContent(configuration: configuration) }
}

private struct ServerSettingsContent: View {
  @ObservedObject private var configuration: BackendConfiguration
  @StateObject private var model: ServerSettingsViewModel
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize
  @Environment(\.scenePhase) private var scenePhase
  @Environment(\.dismiss) private var dismiss
  @FocusState private var editing: Bool
  init(configuration: BackendConfiguration) {
    self.configuration = configuration
    _model = StateObject(wrappedValue: ServerSettingsViewModel(configuration: configuration))
  }
  private var displayedConfiguration: String {
    guard let url = configuration.baseURL else { return "Unconfigured" }
    // Break opportunities affect presentation only. Storage, requests and the
    // spoken label continue to use the original URL.
    let address = url.absoluteString.map { String($0) }.joined(separator: "\u{200B}")
    return "Configured:\n" + address
  }

  var body: some View {
    VStack(spacing: 0) {
      ScrollView {
        VStack(alignment: .leading, spacing: 20) {
          Text("Server Settings").font(PremiumTheme.TypeStyle.title).accessibilityAddTraits(
            .isHeader)
          PremiumCard {
            Text("Backend URL").font(.headline).accessibilityAddTraits(.isHeader)
            TextField("https://your-server.example", text: $model.input, axis: .vertical)
              .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never)
              .autocorrectionDisabled().font(.body).textFieldStyle(.roundedBorder)
              .lineLimit(1...3).frame(minHeight: 44)
              .accessibilityLabel("Backend URL").accessibilityIdentifier("server.url")
              .focused($editing)
            Text(verbatim: displayedConfiguration)
              .fixedSize(horizontal: false, vertical: true)
              .padding(.vertical, 4).padding(.trailing, 8)
              .frame(maxWidth: .infinity, alignment: .leading)
              .accessibilityLabel(
                Text(
                  verbatim: configuration.baseURL.map {
                    "Configured server address, \($0.absoluteString)"
                  } ?? "Unconfigured")
              )
              .accessibilityIdentifier("server.configuration")
            Divider().overlay(PremiumTheme.border)
            Button("Test Connection") {
              editing = false
              model.testConnection()
            }
            .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
            .disabled(!model.canTestConnection).accessibilityIdentifier("server.test")
            if configuration.health == .checking {
              ProgressView("Testing connection…").progressViewStyle(HealthProgressStyle())
              Button("Cancel Connection Test") { model.cancelCheck() }
                .accessibilityIdentifier("server.cancel")
            }
            Text(configuration.health.message)
              .fixedSize(horizontal: false, vertical: true)
              .accessibilityIdentifier("server.result")
            if let error = model.error {
              Text(error).foregroundStyle(PremiumTheme.error)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("server.error")
            }
            Button("Clear Configuration") { model.clear() }
              .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
              .accessibilityIdentifier("server.clear")
          }
          DisclosureGroup("Connection and permission guidance") {
            Text("Use your team's HTTPS backend address. Saving does not contact the server.")
            PremiumNotice(
              text:
                "On a physical iPhone, localhost, 127.0.0.1 and ::1 refer to the phone. Use the server’s reachable HTTPS hostname. Connection tests send no image or audio. Server Reachable means HTTP liveness only, not AI readiness. Snapshots leave this phone only when you press Ask.",
              symbol: "network")
          }
          .padding(.vertical, 12)
        }
        .font(.body).foregroundStyle(PremiumTheme.text)
        .buttonStyle(AccessibleActionStyle()).padding(24)
      }
      .scrollDismissesKeyboard(.interactively)
    }
    .background(PremiumTheme.background)
    .tint(PremiumTheme.accent)
    .safeAreaInset(edge: .bottom) {
      VStack(spacing: 0) {
        Button {
          editing = false
          model.save()
        } label: {
          Text(dynamicTypeSize.isAccessibilitySize ? "Save" : "Save Configuration")
        }
        .accessibilityLabel("Save Configuration")
        .accessibilityHint("Saves on this iPhone. Saving does not contact the server.")
        .accessibilityIdentifier("server.save")
        .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
      }
      .padding(.horizontal, 24).padding(.vertical, 12)
      .background(PremiumTheme.background)
    }
    .modifier(
      PremiumNavigationChrome(
        title: "Settings", backIdentifier: "server.back", onBack: { dismiss() })
    )
    .onAppear { model.reload() }
    .onDisappear { model.cancelCheck() }
    .onChange(of: scenePhase) { _, phase in if phase != .active { model.cancelCheck() } }
  }
}

#Preview("Settings · dark") {
  NavigationStack { ServerSettingsView() }
    .environmentObject(BackendConfiguration(store: MemoryBackendURLStore()))
    .preferredColorScheme(.dark)
}
