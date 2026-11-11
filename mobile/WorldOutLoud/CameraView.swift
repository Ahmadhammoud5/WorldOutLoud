import SwiftUI

struct CameraView: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var camera = CameraManager()
    @State private var showsQuestion = false

    var body: some View {
        ZStack {
            CameraPreview(session: camera.session)
                .accessibilityLabel("Local camera preview")
                .accessibilityHidden(camera.status != .running)
            if camera.status != .running {
                Color(uiColor: .systemBackground)
                ScrollView {
                    VStack(spacing: 24) {
                        if camera.status == .requestingPermission || camera.status == .starting {
                            ProgressView().accessibilityLabel("Starting camera")
                        }
                        Text(title)
                            .font(.title2.bold())
                            .accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier("camera.status")
                        Text(message)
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
                Button("Ask a question", systemImage: "questionmark.bubble") { showsQuestion = true }
                    .accessibilityIdentifier("camera.question")
            }
            ToolbarItem(placement: .topBarLeading) {
                Button("Back", systemImage: "chevron.left") { dismiss() }
                    .accessibilityHint("Closes the preview and stops the camera.")
                    .accessibilityIdentifier("camera.close")
            }
        }
        .sheet(isPresented: $showsQuestion) {
            NavigationStack {
                questionScreen
                    .safeAreaInset(edge: .top) {
                        HStack {
                            Button("Done") { showsQuestion = false }
                                .font(.body)
                                .foregroundStyle(.primary)
                                .buttonStyle(.plain)
                                .frame(minWidth: 44, minHeight: 44)
                                .accessibilityIdentifier("question.close")
                            Spacer()
                        }
                        .padding(.horizontal, 24)
                        .background(Color(uiColor: .systemBackground))
                    }
            }
        }
        .safeAreaInset(edge: .bottom) {
            Text("Frames stay on this phone until you press Ask. Nothing is saved.")
                .font(.footnote)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity)
                .padding()
                .background(Color(uiColor: .systemBackground))
                .accessibilityIdentifier("camera.privacy")
        }
        .onAppear { if scenePhase == .active { camera.start() } }
        .onDisappear { camera.stop() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { camera.start() }
            else { camera.stop() }
        }
    }

    @ViewBuilder
    private var questionScreen: some View {
        #if DEBUG && targetEnvironment(simulator)
        if let scenario = SnapshotTestScenario.current {
            SnapshotQuestionView(client: scenario.client, isDemo: true) { scenario.frame }
        } else {
            SnapshotQuestionView { camera.latestFrame }
        }
        #else
        SnapshotQuestionView { camera.latestFrame }
        #endif
    }

    private var title: String {
        switch camera.status {
        case .denied: "Camera access denied"
        case .restricted: "Camera access restricted"
        case .unavailable: "Camera unavailable"
        case .simulator: "Camera unavailable in Simulator"
        case .interrupted: "Camera interrupted"
        case .failed: "Camera could not start"
        case .stopped: "Camera paused"
        default: "Starting camera"
        }
    }

    private var message: String {
        switch camera.status {
        case .denied: "You can enable camera access for WorldOutLoud in Settings."
        case .restricted: "Camera use is restricted on this iPhone. Review its device restrictions."
        case .unavailable: "A rear camera is not available on this device."
        case .simulator: "A live iPhone camera is not available in Simulator. Run this app on a physical iPhone to see a preview."
        case .interrupted: "The camera is temporarily unavailable. The preview will resume when possible, or you can try again."
        case .failed: "The camera stopped or could not be configured. Try again."
        case .stopped: "The camera stops when you leave this screen or the app is inactive."
        case .requestingPermission: "Allow camera access in the system prompt to use a local preview."
        default: "Preparing the local camera preview."
        }
    }
}
