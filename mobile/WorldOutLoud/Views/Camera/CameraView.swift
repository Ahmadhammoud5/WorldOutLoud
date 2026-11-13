import SwiftUI

struct CameraView: View {
    // StateObject's lazy construction owns exactly one capture session per visit.
    @StateObject private var camera = CameraManager()
    var body: some View { CameraScreen(camera: camera) }
}

private struct CameraScreen: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @EnvironmentObject private var configuration: BackendConfiguration
    @ObservedObject var camera: CameraManager
    @StateObject private var streaming: CameraStreamingModel
    private enum Sheet: String, Identifiable {
        case question, streaming
        var id: String { rawValue }
    }
    @State private var activeSheet: Sheet?

    init(camera: CameraManager) {
        self.camera = camera
        _streaming = StateObject(wrappedValue: AppDependencies.makeStreaming(camera: camera))
    }

    var body: some View {
        ZStack {
            // Transfer the preview layer to the streaming sheet, not the
            // capture session. Only one preview layer is bound at a time.
            if activeSheet != .streaming {
                CameraPreview(session: camera.session)
                    .accessibilityLabel("Local camera preview")
                    .accessibilityHidden(camera.status != .running)
            }
            if camera.status != .running {
                Color(uiColor: .systemBackground)
                ScrollView {
                    VStack(spacing: 24) {
                        if camera.status == .requestingPermission || camera.status == .starting {
                            ProgressView().accessibilityLabel("Starting camera")
                        }
                        Text(camera.statusTitle)
                            .font(.title2.bold())
                            .accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier("camera.status")
                        Text(camera.statusMessage)
                            .font(.body)
                            .accessibilityIdentifier("camera.message")
                        if camera.status == .denied {
                            Button("Open Settings") {
                                guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
                                UIApplication.shared.open(url)
                            }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.large)
                            .accessibilityHint("Opens this app’s settings so you can review camera permission.")
                            .accessibilityIdentifier("camera.settings")
                        }
                        if [.unavailable, .failed, .interrupted].contains(camera.status) {
                            Button("Try Again") { camera.retry() }
                                .buttonStyle(.borderedProminent)
                                .controlSize(.large)
                                .accessibilityIdentifier("camera.retry")
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.center)
                    .padding(24)
                    .frame(maxWidth: 520)
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .foregroundStyle(.primary)
        .navigationTitle("Camera")
        .navigationBarTitleDisplayMode(.inline)
        .navigationBarBackButtonHidden(true)
        .toolbar(.visible, for: .navigationBar)
        .toolbarBackground(Color(uiColor: .systemBackground), for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button("Ask a question", systemImage: "questionmark.bubble") { activeSheet = .question }
                    .accessibilityIdentifier("camera.question")
                    .accessibilityHint("Opens a local voice question. Recording starts only when you press Record.")
            }
            ToolbarItem(placement: .topBarLeading) {
                Button("Back", systemImage: "chevron.left") { dismiss() }
                    .accessibilityHint("Closes the preview and stops the camera.")
                    .accessibilityIdentifier("camera.close")
            }
        }
        .sheet(item: $activeSheet) { sheet in
            NavigationStack {
                switch sheet {
                case .question: questionScreen
                case .streaming: CameraStreamingView(model: streaming, camera: camera)
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 8) {
                Text("Send to AI uploads your question. Start Streaming separately sends sampled camera frames to your consented session. Nothing uploads automatically.")
                    .font(.footnote)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .accessibilityIdentifier("camera.privacy")
                Button("Streaming") { activeSheet = .streaming }
                    .buttonStyle(AccessibleActionStyle())
                    .accessibilityIdentifier("camera.streaming")
                    .accessibilityHint("Opens explicit Start and Stop controls for your consented session, or a labeled development diagnostic.")
            }
            .padding()
            .background(Color(uiColor: .systemBackground))
        }
        .onAppear {
            streaming.observe(configuration: configuration)
            streaming.cameraStatusChanged(camera.status)
            if scenePhase == .active { camera.start() }
        }
        .onChange(of: camera.status) { _, status in streaming.cameraStatusChanged(status) }
        .onDisappear { streaming.leaveCamera(); camera.stop() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { camera.start() }
            else { streaming.becameInactive(); camera.stop() }
        }
    }

    @ViewBuilder
    private var questionScreen: some View {
        #if DEBUG && targetEnvironment(simulator)
        if let model = VoiceRecordingTestScenario.model(snapshotProvider: {
            SnapshotTestScenario.current?.frame ?? camera.latestFrame
        }) {
            VoiceRecordingView(model: model, isDemo: true)
        } else {
            VoiceRecordingView(snapshotProvider: { camera.latestFrame })
        }
        #else
        VoiceRecordingView(snapshotProvider: { camera.latestFrame })
        #endif
    }

}
