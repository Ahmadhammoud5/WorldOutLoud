import SwiftUI

/// Earlier development tools (Settings › Developer tools › Other tools): one-snapshot camera questions, local voice
/// recording and the snapshot server address. The everyday app is the Live shell (LiveAppShell).
struct OpeningScreen: View {
    var onClose: (() -> Void)? = nil
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var showsCamera = false
    @State private var showsHelp = false

    var body: some View {
        VStack(spacing: 0) {
            // Starts the scroll view below the status bar: content is clipped there, never drawn faded under it.
            Rectangle().fill(PremiumTheme.background).frame(height: 1).accessibilityHidden(true)
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    header
                    if let onClose {
                        Button("Close developer tools", systemImage: "xmark") { onClose() }
                            .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                            .accessibilityIdentifier("opening.close")
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Hello!").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                        Text("How can I help you today?").font(.title2)
                            .foregroundStyle(PremiumTheme.secondaryText)
                    }
                    hero
                    Text("Quick Actions").font(PremiumTheme.TypeStyle.heading).accessibilityAddTraits(.isHeader)
                    Grid(horizontalSpacing: 14, verticalSpacing: 14) {
                        GridRow {
                            cameraAction
                            if !dynamicTypeSize.isAccessibilitySize { voiceAction }
                        }
                        if dynamicTypeSize.isAccessibilitySize { GridRow { voiceAction } }
                        GridRow {
                            settingsAction
                            if !dynamicTypeSize.isAccessibilitySize { helpAction }
                        }
                        if dynamicTypeSize.isAccessibilitySize { GridRow { helpAction } }
                    }.buttonStyle(.plain)
                    PremiumNotice(text: "Camera questions upload only with Send to AI. Home voice recordings stay on this iPhone.", symbol: "lock.shield")
                        .accessibilityIdentifier("opening.cameraStatus")
                    #if DEBUG
                    if let reply = AssistantTestScenario.speechDiagnostic() {
                        NavigationLink("Native Speech Test — Mock Answer") {
                            VoiceRecordingView(diagnosticReply: reply)
                        }
                        .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                        .accessibilityIdentifier("opening.speechDiagnostic")
                    }
                    #endif
                }
                .frame(maxWidth: 620).padding(20).frame(maxWidth: .infinity)
            }
            .accessibilityIdentifier("opening.content")
        }
        .premiumScreen()
        .navigationTitle("WorldOutLoud")
        .toolbar(.hidden, for: .navigationBar)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if !dynamicTypeSize.isAccessibilitySize { bottomNavigation }
        }
        .navigationDestination(isPresented: $showsCamera) { CameraView() }
        .sheet(isPresented: $showsHelp) {
            NavigationStack {
                ScrollView {
                    VStack(alignment: .leading, spacing: 24) {
                        PremiumHeader(title: "Getting started", subtitle: "Your accessible AI companion", symbol: "accessibility")
                        PremiumCard {
                            Text("Camera questions").font(.title2.bold())
                            Text("Open Camera, choose Ask a question, then Record. Stop to review the recording and choose Send to AI to upload one snapshot and your question to your configured server.")
                            Text("Local voice recording").font(.title2.bold())
                            Text("Voice Question from Home records locally. It does not upload or transcribe audio.")
                            Text("Live assistant").font(.title2.bold())
                            Text("Close these tools and use the main app for six-digit pairing, continuous privacy-protected camera streaming, automatic conversation and obstacle warnings.")
                        }
                        PremiumNotice(text: "Answers describe the submitted snapshot and can be uncertain. This helper does not replace a white cane or guide dog.", symbol: "info.circle")
                    }.padding(24)
                }.premiumScreen()
                    .toolbar(.hidden, for: .navigationBar)
                    .safeAreaInset(edge: .top) {
                        HStack {
                            Text("Help").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                            Spacer()
                            Button("Done") { showsHelp = false }
                                .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                                .frame(maxWidth: 140)
                                .accessibilityIdentifier("opening.helpDone")
                        }.padding(16).background(PremiumTheme.background)
                    }
            }
        }
    }

    private var cameraAction: some View {
        Button { showsCamera = true } label: {
            OceanQuickActionLabel(title: "Camera questions", detail: "Ask about one snapshot", symbol: "camera.viewfinder")
        }.accessibilityIdentifier("opening.quickCamera")
    }

    private var voiceAction: some View {
        NavigationLink { voiceScreen } label: {
            OceanQuickActionLabel(title: "Voice Question", detail: "Record locally", symbol: "mic.fill")
        }.accessibilityIdentifier(dynamicTypeSize.isAccessibilitySize ? "opening.voice" : "opening.quickVoice")
    }

    private var settingsAction: some View {
        NavigationLink { ServerSettingsView() } label: {
            OceanQuickActionLabel(title: "Server Settings", detail: "Configure your connection", symbol: "slider.horizontal.3")
        }.accessibilityIdentifier(dynamicTypeSize.isAccessibilitySize ? "opening.settings" : "opening.quickSettings")
    }

    private var helpAction: some View {
        Button { showsHelp = true } label: {
            OceanQuickActionLabel(title: "Getting started", detail: "Privacy and guidance", symbol: "questionmark.circle")
        }.accessibilityIdentifier("opening.quickHelp")
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            if !dynamicTypeSize.isAccessibilitySize {
                Image(systemName: "accessibility")
                    .font(.title.weight(.medium)).frame(width: 50, height: 50)
                    .foregroundStyle(PremiumTheme.navy)
                    .background(PremiumTheme.teal, in: RoundedRectangle(cornerRadius: 16))
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(dynamicTypeSize.isAccessibilitySize ? "World\nOut\nLoud" : "WorldOutLoud")
                    .font(.title2.bold()).foregroundStyle(PremiumTheme.text)
                    .accessibilityLabel("WorldOutLoud").accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("opening.title")
                Text("AI Visual Assistant").font(.subheadline).foregroundStyle(PremiumTheme.secondaryText)
                    .accessibilityIdentifier("opening.subtitle")
            }.fixedSize(horizontal: false, vertical: true)
            if !dynamicTypeSize.isAccessibilitySize {
                Spacer(minLength: 0)
                Button { showsHelp = true } label: { Image(systemName: "info.circle") }
                    .buttonStyle(PremiumIconButtonStyle())
                    .accessibilityLabel("Help")
                    .accessibilityIdentifier("opening.headerHelp")
            }
        }
    }

    private var hero: some View {
        VStack(alignment: .leading, spacing: 18) {
            if dynamicTypeSize.isAccessibilitySize { startCameraButton }
            HStack {
                OceanAssistantOrb(size: dynamicTypeSize.isAccessibilitySize ? 72 : 112)
                Spacer()
                if !dynamicTypeSize.isAccessibilitySize {
                    Label("Camera + Voice", systemImage: "sparkles")
                        .font(.subheadline.weight(.semibold)).padding(10)
                        .background(PremiumTheme.navy, in: Capsule())
                }
            }.accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 12) {
                Text("See the world\nout loud").font(.largeTitle.bold())
                    .fixedSize(horizontal: false, vertical: true)
                Text("Point your camera, ask a question, and let WorldOutLoud describe your surroundings.")
                    .font(.body).fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            if !dynamicTypeSize.isAccessibilitySize { startCameraButton }
        }
        .foregroundStyle(.white).padding(24).frame(maxWidth: .infinity, alignment: .leading)
        .background(PremiumTheme.hero, in: RoundedRectangle(cornerRadius: 30))
        .overlay(RoundedRectangle(cornerRadius: 30).strokeBorder(PremiumTheme.teal.opacity(0.5)))
    }

    private var startCameraButton: some View {
            Button { showsCamera = true } label: { Label("Start Camera", systemImage: "camera.fill") }
                .buttonStyle(AccessibleActionStyle())
                .accessibilityHint("Opens a local camera preview. Camera permission is required on an iPhone.")
                .accessibilityIdentifier("opening.startCamera")
    }

    private var bottomNavigation: some View {
        // A single row avoids nested scrolling. Accessibility sizes use the cards.
        HStack(alignment: .center, spacing: 8) {
                dockLabel("Home", symbol: "house.fill", selected: true)
                    .accessibilityElement(children: .combine)
                    .accessibilityAddTraits(.isSelected).accessibilityIdentifier("opening.home")
                NavigationLink { voiceScreen } label: { dockLabel("Voice", symbol: "mic.fill") }
                    .accessibilityIdentifier("opening.voice")
                    .accessibilityHint("Opens local voice recording. Nothing is uploaded from this screen.")
                Button { showsHelp = true } label: { dockLabel("Help", symbol: "questionmark.circle") }
                    .accessibilityIdentifier("opening.help")
                NavigationLink { ServerSettingsView() } label: { dockLabel("Settings", symbol: "gearshape") }
                    .accessibilityIdentifier("opening.settings")
        }.padding(10)
        .fixedSize(horizontal: false, vertical: true)
        .background(PremiumTheme.navy, in: RoundedRectangle(cornerRadius: 26))
        .padding(.horizontal, 16).padding(.vertical, 8)
        .background(PremiumTheme.background)
    }

    private func dockLabel(_ title: String, symbol: String, selected: Bool = false) -> some View {
        VStack(spacing: 6) {
            Image(systemName: symbol).font(.title3).accessibilityHidden(true)
            Text(title).font(.footnote.weight(.semibold))
        }
        .frame(maxWidth: .infinity, minHeight: 52).padding(6)
        .foregroundStyle(selected ? PremiumTheme.navy : .white)
        .background(selected ? PremiumTheme.teal : .clear, in: RoundedRectangle(cornerRadius: 18))
        .contentShape(RoundedRectangle(cornerRadius: 18))
    }

    @ViewBuilder private var voiceScreen: some View {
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
