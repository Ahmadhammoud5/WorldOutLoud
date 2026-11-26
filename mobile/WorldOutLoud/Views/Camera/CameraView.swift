import SwiftUI

struct CameraView: View {
    // StateObject's lazy construction owns exactly one capture session per visit.
    @StateObject private var camera = CameraManager()
    var body: some View { CameraScreen(camera: camera) }
}

private struct CameraScreen: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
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
                PremiumTheme.background
                ScrollView {
                  VStack(spacing: 16) {
                    PremiumCard {
                        Image(systemName: "camera.viewfinder")
                            .font(.system(size: 48, weight: .light))
                            .foregroundStyle(PremiumTheme.accent).accessibilityHidden(true)
                        if camera.status == .requestingPermission || camera.status == .starting {
                            ProgressView().accessibilityLabel("Starting camera")
                        }
                        Text(camera.statusTitle)
                            .font(.title2.bold())
                            .accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier("camera.status")
                        if dynamicTypeSize.isAccessibilitySize {
                            DisclosureGroup("Camera guidance") { cameraMessage }
                        } else { cameraMessage }
                        if camera.status == .denied {
                            Button("Open Settings") {
                                guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
                                UIApplication.shared.open(url)
                            }
                            .buttonStyle(AccessibleActionStyle())
                            .controlSize(.large)
                            .accessibilityHint("Opens this app’s settings so you can review camera permission.")
                            .accessibilityIdentifier("camera.settings")
                        }
                        if [.unavailable, .failed, .interrupted].contains(camera.status) {
                            Button("Try Again") { camera.retry() }
                                .buttonStyle(AccessibleActionStyle())
                                .controlSize(.large)
                                .accessibilityIdentifier("camera.retry")
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.center)
                    .padding(24)
                    .frame(maxWidth: 520)
                    .frame(maxWidth: .infinity)
                    if dynamicTypeSize.isAccessibilitySize { cameraControls }
                  }
                }
            } else if dynamicTypeSize.isAccessibilitySize {
                VStack {
                    Spacer()
                    ScrollView { cameraControls }.frame(maxHeight: 300)
                        .background(PremiumTheme.surface)
                }
            }
        }
        .foregroundStyle(PremiumTheme.text)
        .tint(PremiumTheme.accent)
        .navigationTitle("Camera")
        .navigationBarTitleDisplayMode(.inline)
        .navigationBarBackButtonHidden(true)
        .toolbar(.visible, for: .navigationBar)
        .toolbarBackground(PremiumTheme.background, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbar {
            if camera.status != .running {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Ask a question", systemImage: "questionmark.bubble") { activeSheet = .question }
                        .accessibilityIdentifier("camera.question")
                        .accessibilityHint("Opens a local voice question. Recording starts only when you press Record.")
                }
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
            .presentationContentInteraction(.scrolls)
        }
        .safeAreaInset(edge: .bottom) {
            if !dynamicTypeSize.isAccessibilitySize { cameraControls }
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

    private var cameraMessage: some View {
        Text(camera.statusMessage).font(.body).accessibilityIdentifier("camera.message")
    }

    private var cameraControls: some View {
            VStack(spacing: 16) {
                Text("Local preview")
                    .font(.subheadline.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
                    .foregroundStyle(PremiumTheme.accent).accessibilityHidden(true)
                Text("Snapshots and audio stay local until you press Send to AI. No automatic uploads.")
                    .font(.footnote)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .accessibilityIdentifier("camera.privacy")
                if camera.status == .running {
                    Button { activeSheet = .question } label: {
                        Label("Ask a question", systemImage: "mic.fill")
                    }
                    .buttonStyle(AccessibleActionStyle())
                    .accessibilityIdentifier("camera.question")
                    .accessibilityHint("Opens a local voice question. Recording starts only when you press Record.")
                }
                Button { activeSheet = .streaming } label: { Label("Streaming", systemImage: "video.badge.waveform") }
                    .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                    .accessibilityIdentifier("camera.streaming")
                    .accessibilityHint("Shows streaming availability or an explicitly enabled development diagnostic.")
            }
            .padding()
            .background(PremiumTheme.surface)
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
