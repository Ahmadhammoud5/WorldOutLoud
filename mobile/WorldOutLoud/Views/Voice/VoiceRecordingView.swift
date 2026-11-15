import SwiftUI

struct VoiceRecordingView: View {
    @EnvironmentObject private var configuration: BackendConfiguration
    @StateObject private var assistant = AssistantQuestionModel()
    @StateObject private var model: VoiceRecordingModel
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @AccessibilityFocusState private var answerFocused: Bool
    @State private var availableWidth: CGFloat = 0
    let diagnosticReply: AssistantReply?
    let isDemo: Bool
    private var streamEvidence: Bool { configuration.streamingCredentials != nil && configuration.useStreamEvidence }
    init(model: VoiceRecordingModel? = nil, isDemo: Bool = false,
         snapshotProvider: (@MainActor () -> CameraFrame?)? = nil, diagnosticReply: AssistantReply? = nil) {
        _model = StateObject(wrappedValue: model ?? VoiceRecordingModel(snapshotProvider: snapshotProvider))
        self.isDemo = isDemo
        self.diagnosticReply = diagnosticReply
    }
    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button { assistant.reset(); model.leave(); dismiss() } label: {
                    Text("Back").font(.body).foregroundStyle(.primary)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minWidth: 44, minHeight: 44)
                }
                .buttonStyle(.plain).accessibilityIdentifier("voice.back")
                Spacer()
            }
            .padding(.horizontal, 24).background(Color(uiColor: .systemBackground))
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 24) {
                        if diagnosticReply != nil {
                            Text("Debug native speech test — mock answers. No backend or upload. Speech starts only when you press Speak Answer.")
                                .accessibilityIdentifier("speech.diagnostic")
                        }
                        if let reply = assistant.reply {
                            Text("Recognized question").font(.headline).accessibilityAddTraits(.isHeader).id("assistant.result")
                            Text(reply.question).textSelection(.enabled).accessibilityIdentifier("assistant.question")
                            Text(diagnosticReply == nil ? (streamEvidence ? "AI answer about selected stream evidence" : "AI answer about the submitted snapshot") : "Mock answer — test data").font(.headline).accessibilityAddTraits(.isHeader)
                            Text(reply.answer).textSelection(.enabled).accessibilityIdentifier("assistant.answer")
                                .accessibilityFocused($answerFocused)
                            if let mode = reply.evidence_mode {
                                Text(mode == "historical" ? "Historical visual memory — this does not show current surroundings." : "Evidence: \(mode). This is one camera sample, not an ongoing guarantee.")
                                    .accessibilityIdentifier("assistant.evidence")
                                Text("Frame: \(reply.frame_id.map { String($0) } ?? (mode == "snapshot" ? "supplied snapshot" : "live view, not stored")). Sampled: \(reply.sampled_at ?? "unverified").")
                            }
                            Text("Speech \(reply.transcription_seconds, specifier: "%.1f")s · Answer \(reply.answering_seconds, specifier: "%.1f")s · Total \(reply.total_seconds, specifier: "%.1f")s")
                            Text(diagnosticReply == nil ? (streamEvidence ? "This describes one selected recent frame. It does not establish current surroundings or navigation safety." : "This describes the submitted snapshot, not a continuously updated view.") : "This fictional answer is not evidence about your surroundings.")
                            speechControls
                            Button("Dismiss Answer") { assistant.dismissAnswer() }.accessibilityIdentifier("assistant.dismiss")
                            Button("Ask Another Question") { assistant.reset(); model.cancel() }.accessibilityIdentifier("assistant.again")
                        }
                        Text(assistant.reply == nil ? "Voice Question" : "Recording controls").font(.title.bold()).accessibilityAddTraits(.isHeader)
                        Text(model.state.title).font(.headline).accessibilityIdentifier("voice.status")
                        if isDemo { Text("Simulator mock controls. No microphone or audio file is used.") }
                        if model.isCameraQuestion {
                            if streamEvidence { Text(configuration.useMemoryQuestions
                                ? "Current questions use the fresh camera view; past questions search this session's visual memory. Historical answers identify their stored evidence. Keep Streaming active."
                                : "Send to AI sends this recording and uses recent Mira-selected evidence from your running session. Keep Streaming active. Missing fresh evidence produces an error.") }
                            Text(streamEvidence
                                 ? "A local snapshot is held only to validate this recording draft. The voice request uses the server's selected frame; it does not upload this snapshot."
                                 : model.snapshot == nil
                                   ? "Record pairs one current camera snapshot with your voice question. Upload only with Send to AI."
                                   : "One snapshot is held in memory with this voice question. It is not a continuously updated view.")
                                .accessibilityIdentifier("voice.snapshot")
                        }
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
                        Button(model.state == .stopped ? "Record Again" : "Record") { assistant.reset(); model.record() }
                            .disabled(!model.canRecord || assistant.isLoading).accessibilityIdentifier("voice.record")
                            .id("assistant.controls")
                            .accessibilityHint("Starts a local microphone recording only when activated.")
                        Button("Stop") { model.stop() }
                            .disabled(model.state != .recording).accessibilityIdentifier("voice.stop")
                            .accessibilityHint(model.state == .recording ? "Stops the current recording without uploading it." : "Available only while recording. Use Record Again to start a new recording.")
                        Button("Cancel and Delete") { assistant.reset(); model.cancel() }
                            .disabled(!model.canCancel).accessibilityIdentifier("voice.cancel")
                        if let message = model.message {
                            Text(model.isCameraQuestion && model.state == .stopped
                                 ? "Recording ready. Upload only when you choose Send to AI." : message)
                                .accessibilityIdentifier("voice.message")
                        }
                        if model.isCameraQuestion {
                            if model.state == .stopped {
                                Button("Send to AI") { assistant.send(model.cameraQuestion) }
                                    .disabled(assistant.isLoading).accessibilityIdentifier("assistant.send")
                                    .accessibilityHint("Uploads this recording and its selected snapshot to your configured HTTPS server.")
                            }
                            if assistant.isLoading {
                                ProgressView("Sending to AI…").progressViewStyle(HealthProgressStyle())
                                    .accessibilityIdentifier("assistant.loading")
                                Button("Cancel Request") { assistant.cancelRequest() }
                                    .accessibilityIdentifier("assistant.cancel")
                            }
                            if let error = assistant.errorMessage {
                                Text(error).accessibilityIdentifier("assistant.error").id("assistant.error")
                            }
                            Text(configuration.baseURL == nil
                                 ? "Configure an approved HTTPS server before recording a question to send."
                                 : "Send to AI uploads one M4A and the snapshot selected for this recording.")
                                .accessibilityIdentifier("assistant.connection")
                            NavigationLink("Server Settings") { ServerSettingsView() }
                                .accessibilityIdentifier("assistant.settings")
                        }
                        Text(model.isCameraQuestion
                             ? "Media stays local until Send to AI. Cancel and Delete, Record Again, leaving or inactivity removes local media. Cancelling a request cannot undo data already uploaded. Audio limit: 60 seconds and 10 MiB."
                             : "Audio stays temporarily on this iPhone. Nothing is uploaded or transcribed. Recordings are deleted when you cancel, record again, leave this screen or the app becomes inactive. Limit: 60 seconds and 10 MiB.")
                            .accessibilityIdentifier("voice.privacy")
                    }.font(.body).foregroundStyle(.primary).buttonStyle(AccessibleActionStyle())
                        .padding(24).frame(maxWidth: .infinity, alignment: .leading)
                }
                .background(Color(uiColor: .systemBackground))
                .toolbar(.hidden, for: .navigationBar)
                .onAppear {
                    model.refreshPermission()
                    #if DEBUG
                    if let diagnosticReply { assistant.presentDiagnostic(diagnosticReply, configuration: configuration) }
                    #endif
                    if model.isCameraQuestion {
                        #if DEBUG && targetEnvironment(simulator)
                        assistant.use(service: ConfiguredAssistantService(configuration: configuration, clientOverride: AssistantTestScenario.service), configuration: configuration)
                        #else
                        assistant.use(service: ConfiguredAssistantService(configuration: configuration), configuration: configuration)
                        #endif
                    }
                }
                .onChange(of: assistant.reply) { previous, reply in
                    if reply != nil {
                        proxy.scrollTo("assistant.result", anchor: .top)
                        answerFocused = true
                    } else if previous != nil {
                        answerFocused = false
                        proxy.scrollTo("assistant.controls", anchor: .top)
                    }
                }
                .onChange(of: assistant.errorMessage) { _, message in
                    if message != nil { proxy.scrollTo("assistant.error", anchor: .center) }
                }
                .onChange(of: configuration.revision) { _, _ in if model.isCameraQuestion { assistant.reset() } }
                .onChange(of: model.state) { _, state in if state != .stopped { assistant.reset() } }
                .onDisappear { assistant.reset(); model.leave() }
                .onChange(of: scenePhase) { _, phase in
                    if phase == .active { model.refreshPermission() }
                    else { assistant.reset(); model.becameInactive() }
                }
            }
        }
        .background(Color(uiColor: .systemBackground))
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { availableWidth = $0 }
    }
    private var speechControls: some View {
        // Compact three-button rows produced an inaccessible-text audit issue.
        // Reserve horizontal speech controls for genuinely wide content.
        let layout = dynamicTypeSize > .large || availableWidth < 600
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
            : AnyLayout(HStackLayout(alignment: .top, spacing: 8))
        return VStack(alignment: .leading, spacing: 12) {
            layout {
                Picker("Answer voice language", selection: $assistant.speechLanguage) {
                    ForEach(AnswerLanguage.allCases) { language in
                        Text(language.title).tag(language)
                    }
                }
                .pickerStyle(.menu).tint(Color(uiColor: .label))
                .accessibilityIdentifier("speech.language")
                Text(assistant.speech.message).accessibilityIdentifier("speech.status")
                    .fixedSize(horizontal: false, vertical: true)
            }
            layout {
                Button("Speak Answer") { assistant.speakAnswer() }
                    .disabled(assistant.speech.isSpeaking)
                    .accessibilityIdentifier("speech.speak")
                    .accessibilityHint("Reads the AI answer using the selected iOS voice.")
                    .frame(maxWidth: .infinity)
                Button("Stop Speaking") { assistant.speech.stop() }
                    .disabled(!assistant.speech.isSpeaking).accessibilityIdentifier("speech.stop")
                    .frame(maxWidth: .infinity)
                Button("Replay Answer") { assistant.speakAnswer() }
                    .accessibilityIdentifier("speech.replay")
                    .accessibilityHint("Starts the answer again from the beginning, stopping any current speech.")
                    .frame(maxWidth: .infinity)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

}
