import SwiftUI

struct OpeningScreen: View {
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var showsCamera = false

    var body: some View {
        ScrollView {
            VStack(spacing: 32) {
                Image(systemName: "viewfinder")
                    .font(.system(size: 64, weight: .light))
                    .foregroundStyle(.blue)
                    .accessibilityHidden(true)

                VStack(spacing: 12) {
                    // Give the long brand readable word breaks without shrinking
                    // the user's chosen accessibility font size.
                    Text(dynamicTypeSize.isAccessibilitySize ? "World\nOut\nLoud" : "WorldOutLoud")
                        .font(.largeTitle.bold())
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityLabel("WorldOutLoud")
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("opening.title")

                    Text("AI Visual Assistant")
                        .font(.title2)
                        .fixedSize(horizontal: false, vertical: true)
                        .foregroundStyle(.primary)
                        .accessibilityIdentifier("opening.subtitle")
                }

                VStack(spacing: 16) {
                    Button {
                        showsCamera = true
                    } label: {
                        Label("Start Camera", systemImage: "camera")
                            .font(.title3.weight(.semibold))
                            .frame(maxWidth: .infinity, minHeight: 60)
                            .padding(.vertical, 8)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .accessibilityLabel("Start Camera")
                    .accessibilityHint("Opens a local camera preview. Camera permission is required on an iPhone.")
                    .accessibilityIdentifier("opening.startCamera")

                    NavigationLink("Server Settings") { ServerSettingsView() }
                        .foregroundStyle(.primary).buttonStyle(.plain)
                        .frame(minHeight: 44).accessibilityIdentifier("opening.settings")

                    NavigationLink("Voice Question") { voiceScreen }
                        .foregroundStyle(.primary).buttonStyle(.plain)
                        .frame(minHeight: 44).accessibilityIdentifier("opening.voice")

                    #if DEBUG
                    if let reply = AssistantTestScenario.speechDiagnostic() {
                        NavigationLink("Native Speech Test — Mock Answer") {
                            VoiceRecordingView(diagnosticReply: reply)
                        }
                        .foregroundStyle(.primary).buttonStyle(.plain).frame(minHeight: 44)
                        .accessibilityIdentifier("opening.speechDiagnostic")
                    }
                    #endif

                    Text("Camera questions upload only with Send to AI. Home voice recordings stay on this iPhone.")
                        .font(.body)
                        .fixedSize(horizontal: false, vertical: true)
                        .foregroundStyle(.primary)
                        .accessibilityIdentifier("opening.cameraStatus")
                }
            }
            .multilineTextAlignment(.center)
            .frame(maxWidth: 520)
            .padding(.horizontal, 24)
            .padding(.vertical, 48)
            .frame(maxWidth: .infinity)
        }
        .background(Color(uiColor: .systemBackground))
        .navigationTitle("WorldOutLoud")
        .toolbar(.hidden, for: .navigationBar)
        .navigationDestination(isPresented: $showsCamera) {
            CameraView()
        }
    }
    @ViewBuilder
    private var voiceScreen: some View {
        #if DEBUG && targetEnvironment(simulator)
        if let model = VoiceRecordingTestScenario.model() {
            VoiceRecordingView(model: model, isDemo: true)
        } else { VoiceRecordingView() }
        #else
        VoiceRecordingView()
        #endif
    }
}

#Preview {
    NavigationStack { OpeningScreen().environmentObject(BackendConfiguration(store: MemoryBackendURLStore())) }
}
