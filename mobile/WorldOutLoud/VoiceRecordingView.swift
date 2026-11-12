import SwiftUI

struct VoiceRecordingView: View {
    @StateObject private var model: VoiceRecordingModel
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dismiss) private var dismiss
    let isDemo: Bool
    init(model: VoiceRecordingModel? = nil, isDemo: Bool = false) {
        _model = StateObject(wrappedValue: model ?? VoiceRecordingModel())
        self.isDemo = isDemo
    }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                Text("Voice Question").font(.title.bold()).accessibilityAddTraits(.isHeader)
                Text(model.state.title).font(.headline).accessibilityIdentifier("voice.status")
                if isDemo { Text("Simulator mock controls. No microphone or audio file is used.") }
                if model.state == .permissionNeeded {
                    Text("Enable microphone access first. Then press Record to begin.")
                    Button("Enable Microphone") { model.requestPermission() }.accessibilityIdentifier("voice.permission")
                }
                if model.state == .denied {
                    Text("Enable Microphone for WorldOutLoud in iPhone Settings, then return here. Recording never starts automatically.")
                    Button("Open Settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                    }.accessibilityIdentifier("voice.settings")
                }
                if model.state == .restricted { Text("Microphone use is restricted by device policy. Ask the device administrator to review restrictions.") }
                if model.state == .recording {
                    Label("Recording in progress", systemImage: "mic.fill")
                        .accessibilityIdentifier("voice.indicator")
                }
                Text("Duration: \(Int(model.elapsed)) seconds. Remaining: \(model.remaining) seconds.")
                    .monospacedDigit().accessibilityIdentifier("voice.duration")
                Button(model.state == .stopped ? "Record Again" : "Record") { model.record() }
                    .disabled(!model.canRecord).accessibilityIdentifier("voice.record")
                    .accessibilityHint("Starts a local microphone recording only when activated.")
                Button("Stop") { model.stop() }
                    .disabled(model.state != .recording).accessibilityIdentifier("voice.stop")
                Button("Cancel and Delete") { model.cancel() }
                    .disabled(!model.canCancel).accessibilityIdentifier("voice.cancel")
                if let message = model.message { Text(message).accessibilityIdentifier("voice.message") }
                Text("Audio stays temporarily on this iPhone. Nothing is uploaded or transcribed. Recordings are deleted when you cancel, record again, leave this screen or the app becomes inactive. Limit: 60 seconds and 10 MiB.")
                    .accessibilityIdentifier("voice.privacy")
            }.font(.body).foregroundStyle(.primary).buttonStyle(VoiceActionStyle())
                .padding(24).frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(Color(uiColor: .systemBackground))
        .toolbar(.hidden, for: .navigationBar)
        .safeAreaInset(edge: .top) {
            HStack {
                Button("Back") { model.leave(); dismiss() }.font(.body).foregroundStyle(.primary)
                    .buttonStyle(.plain).frame(minWidth: 44, minHeight: 44).accessibilityIdentifier("voice.back")
                Spacer()
            }.padding(.horizontal, 24).background(Color(uiColor: .systemBackground))
        }
        .onAppear { model.refreshPermission() }
        .onDisappear { model.leave() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { model.refreshPermission() }
            else { model.becameInactive() }
        }
    }
}
private struct VoiceActionStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.body.weight(.semibold))
            .foregroundStyle(Color(uiColor: .systemBackground))
            .padding(.horizontal, 16).padding(.vertical, 12).frame(minHeight: 44)
            .background(Color(uiColor: .label), in: RoundedRectangle(cornerRadius: 12))
    }
}
