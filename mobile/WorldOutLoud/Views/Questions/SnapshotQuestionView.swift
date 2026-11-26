import SwiftUI

struct SnapshotQuestionView: View {
    @EnvironmentObject private var configuration: BackendConfiguration
    @StateObject private var model: SnapshotQuestionModel
    @Environment(\.scenePhase) private var scenePhase
    @FocusState private var editing: Bool
    let frame: @MainActor () -> CameraFrame?
    let isDemo: Bool
    let usesConfiguration: Bool

    init(client: (any AskServing)? = nil, isDemo: Bool = false,
         frame: @escaping @MainActor () -> CameraFrame?) {
        _model = StateObject(wrappedValue: SnapshotQuestionModel(client: client ?? AskAPIClient()))
        self.frame = frame
        self.isDemo = isDemo
        usesConfiguration = client == nil
    }

    var body: some View {
        ScrollView {
          VStack(alignment: .leading, spacing: 24) {
            PremiumCard {
                PremiumHeader(title: "Ask about one snapshot", subtitle: "Ask sends one current JPEG and your typed question. It does not send a video stream.", symbol: "text.bubble")
                TextField("Your question", text: $model.question, axis: .vertical)
                    .buttonStyle(AccessibleActionStyle())
          .font(.body)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityLabel("Your question")
                    .focused($editing)
                    .disabled(model.isLoading)
                    .accessibilityIdentifier("question.input")
                Button("Ask") {
                    editing = false
                    model.submit(frame: frame())
                }
                .frame(minHeight: 44)
                .disabled(model.isLoading)
                .accessibilityHint("Uploads one snapshot only when you activate this button.")
                .accessibilityIdentifier("question.ask")
            }
            if model.isLoading {
                PremiumCard {
                    ProgressView("Asking about this snapshot…")
                        .accessibilityIdentifier("question.loading")
                    Button("Cancel request") { model.cancel() }
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("question.cancel")
                }
            }
            if let reply = model.reply {
                PremiumCard {
                    Text("AI answer about the submitted snapshot").font(.headline)
                    Text(reply.answer).textSelection(.enabled).accessibilityIdentifier("question.answer")
                    Text("Model: \(reply.model)").accessibilityIdentifier("question.model")
                    Text("This answer describes the submitted snapshot, not a continuously updated view.")
                }
            }
            if let error = model.errorMessage {
                PremiumCard {
                    Text("Request failed").font(.headline)
                    Text(error).foregroundStyle(PremiumTheme.error).accessibilityIdentifier("question.error")
                    Text("To retry, check the connection or camera, then press Ask again for a fresh snapshot.")
                }
            }
            NavigationLink("Server Settings") { ServerSettingsView() }
                .frame(minHeight: 44).accessibilityIdentifier("question.settings")
            PremiumCard {
                Text(isDemo ? "Simulator test fixture and mock response. No network connection."
                     : (configuration.baseURL == nil ? "Configure a server in Server Settings before asking. No automatic uploads." : "Ask sends one snapshot to your configured server. No automatic uploads."))
                    .accessibilityIdentifier("question.connection")
            }
          }
          .buttonStyle(AccessibleActionStyle())
          .font(.body)
          .padding(24)
          .frame(maxWidth: .infinity, alignment: .leading)
          }
        .premiumScreen()
        .navigationTitle("Snapshot question")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { if usesConfiguration { model.use(client: ConfiguredAskService(configuration: configuration)) } }
        .onChange(of: configuration.revision) { _, _ in model.cancel() }
        .onDisappear { model.cancel() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { model.cancel() } }
    }
}

#Preview("Snapshot · largest text") {
    NavigationStack { SnapshotQuestionView(frame: { nil }) }
        .environmentObject(BackendConfiguration(store: MemoryBackendURLStore()))
        .dynamicTypeSize(.accessibility5)
}
