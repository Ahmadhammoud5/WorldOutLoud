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
  @State private var presentationHeight: CGFloat = 0
  let diagnosticReply: AssistantReply?
  let isDemo: Bool
  init(
    model: VoiceRecordingModel? = nil, isDemo: Bool = false,
    snapshotProvider: (@MainActor () -> CameraFrame?)? = nil, diagnosticReply: AssistantReply? = nil
  ) {
    _model = StateObject(
      wrappedValue: model ?? VoiceRecordingModel(snapshotProvider: snapshotProvider))
    self.isDemo = isDemo
    self.diagnosticReply = diagnosticReply
  }
  var body: some View {
    VStack(spacing: 0) {
      ScrollViewReader { proxy in
        ScrollView {
          VStack(alignment: .leading, spacing: 24) {
            if diagnosticReply != nil {
              Text(
                "Debug native speech test — mock answers. No backend or upload. Speech starts only when you press Speak Answer."
              )
              .accessibilityIdentifier("speech.diagnostic")
            }
            if let reply = assistant.reply {
              VStack(alignment: .leading, spacing: 24) {
                PremiumCard {
                  Text(
                    diagnosticReply == nil
                      ? "AI answer about the submitted snapshot" : "Mock answer — test data"
                  )
                  .font(.headline).accessibilityAddTraits(.isHeader)
                  Text(reply.answer).font(.title3).lineSpacing(6).textSelection(.enabled)
                    .accessibilityIdentifier("assistant.answer")
                    .accessibilityFocused($answerFocused)
                }
                .frame(minHeight: presentationHeight, alignment: .top)
                .modifier(PremiumAnswerReveal())
                PremiumCard {
                  Text("Recognized question").font(.headline).accessibilityAddTraits(.isHeader)
                  Text(reply.question).textSelection(.enabled).accessibilityIdentifier(
                    "assistant.question")
                  Text(
                    diagnosticReply == nil
                      ? "This describes the submitted snapshot, not a continuously updated view."
                      : "This fictional answer is not evidence about your surroundings.")
                }
                if dynamicTypeSize > .large {
                  PremiumCard { speechControls }
                }
                if dynamicTypeSize > .large { askAnotherButton }
              }
              .frame(minHeight: presentationHeight, alignment: .top)
              .id("assistant.result")
            }
            PremiumCard(padding: 16, spacing: 12) {
              Text(assistant.reply == nil ? "Voice Question" : "Recording controls").font(
                PremiumTheme.TypeStyle.heading
              ).accessibilityAddTraits(.isHeader)
              PremiumStatus(
                text: model.state.title,
                symbol: recordingHasError
                  ? "exclamationmark.circle"
                  : (model.state == .stopped ? "checkmark.circle" : "mic"),
                isError: recordingHasError, identifier: "voice.status")
              if isDemo {
                Text("Simulator mock controls. No microphone or audio file is used.")
                  .font(.subheadline).fixedSize(horizontal: false, vertical: true)
              }
              if model.isCameraQuestion {
                Text(
                  model.snapshot == nil
                    ? "Record pairs one current snapshot with your question. Upload only with Send to AI."
                    : "One snapshot is held in memory with this recording. It is not a live view."
                )
                .font(.subheadline).fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("voice.snapshot")
              }
              if model.state == .permissionNeeded {
                Text("Enable microphone access first. Then press Record to begin.")
                Button("Enable Microphone") { model.requestPermission() }.accessibilityIdentifier(
                  "voice.permission")
              }
              if model.state == .denied {
                Text(
                  "Enable Microphone for WorldOutLoud in iPhone Settings, then return here. Recording never starts automatically."
                )
                Button("Open Settings") {
                  if let url = URL(string: UIApplication.openSettingsURLString) {
                    UIApplication.shared.open(url)
                  }
                }.accessibilityIdentifier("voice.settings")
              }
              if model.state == .restricted {
                Text(
                  "Microphone use is restricted by device policy. Ask the device administrator to review restrictions."
                )
              }
              if [.starting, .stopping, .cleaning, .requestingPermission].contains(model.state) {
                ProgressView(model.state.title).progressViewStyle(HealthProgressStyle())
              }
              if !dynamicTypeSize.isAccessibilitySize {
                OceanAssistantOrb(
                  phase: assistant.isLoading ? .processing : (assistant.speech.isSpeaking ? .speaking : (model.state == .recording ? .listening : .idle)), size: 72)
                  .frame(maxWidth: .infinity)
              }
              if model.state == .recording { RecordingVisual(isRecording: true) }
              if model.state == .recording {
                Label("Recording in progress", systemImage: "mic.fill")
                  .accessibilityIdentifier("voice.indicator")
              }
              Text(
                "Duration: \(Int(model.elapsed)) seconds. Remaining: \(model.remaining) seconds."
              )
              .font(.subheadline).monospacedDigit().foregroundStyle(PremiumTheme.secondaryText)
              .fixedSize(horizontal: false, vertical: true)
              .accessibilityIdentifier("voice.duration")
            }
            Button(model.state == .stopped ? "Record Again" : "Record") {
              assistant.reset()
              model.record()
            }
            .disabled(!model.canRecord || assistant.isLoading).accessibilityIdentifier(
              "voice.record"
            )
            .id("assistant.controls")
            .accessibilityHint("Starts a local microphone recording only when activated.")
            Button("Stop") { model.stop() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
              .disabled(model.state != .recording).accessibilityIdentifier("voice.stop")
              .accessibilityHint(
                model.state == .recording
                  ? "Stops the current recording without uploading it."
                  : "Available only while recording. Use Record Again to start a new recording.")
            Button("Cancel and Delete") {
              assistant.reset()
              model.cancel()
            }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
              .disabled(!model.canCancel).accessibilityIdentifier("voice.cancel")
            if let message = model.message {
              Text(
                model.isCameraQuestion && model.state == .stopped
                  ? "Recording ready. Upload only when you choose Send to AI." : message
              )
              .accessibilityIdentifier("voice.message")
            }
            if model.isCameraQuestion {
              VStack(alignment: .leading, spacing: 24) {
                if assistant.isLoading {
                  ProgressView("Sending to AI…").progressViewStyle(HealthProgressStyle())
                    .accessibilityIdentifier("assistant.loading")
                  Button("Cancel Request") { assistant.cancelRequest() }
                    .accessibilityIdentifier("assistant.cancel")
                }
                if let error = assistant.errorMessage {
                  Text(error).foregroundStyle(PremiumTheme.error).padding(20)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(PremiumTheme.surface, in: RoundedRectangle(cornerRadius: 18))
                    .accessibilityIdentifier("assistant.error").id("assistant.error")
                }
                if model.state == .stopped {
                  Button("Send to AI") { assistant.send(model.cameraQuestion) }
                    .disabled(assistant.isLoading).accessibilityIdentifier("assistant.send")
                    .accessibilityHint(
                      "Uploads this recording and its selected snapshot to your configured HTTPS server."
                    )
                }
                Text(
                  configuration.baseURL == nil
                    ? "Configure an approved HTTPS server before recording a question to send."
                    : "Send to AI uploads one M4A and the snapshot selected for this recording."
                )
                .accessibilityIdentifier("assistant.connection")
                NavigationLink("Server Settings") { ServerSettingsView() }
                  .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                  .accessibilityIdentifier("assistant.settings")
              }
              .frame(
                minHeight: assistant.isLoading || assistant.errorMessage != nil
                  ? presentationHeight : 0, alignment: .top
              )
              .id("assistant.feedback")
            }
            PremiumNotice(
              text: model.isCameraQuestion
                ? "Media stays local until Send to AI. Cancel and Delete, Record Again, leaving or inactivity removes local media. Cancelling a request cannot undo data already uploaded. Audio limit: 60 seconds and 10 MiB."
                : "Audio stays temporarily on this iPhone. Nothing is uploaded or transcribed. Recordings are deleted when you cancel, record again, leave this screen or the app becomes inactive. Limit: 60 seconds and 10 MiB.",
              symbol: "lock.shield"
            )
            .accessibilityIdentifier("voice.privacy")
          }.font(.body).foregroundStyle(PremiumTheme.text).buttonStyle(AccessibleActionStyle())
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityIdentifier("voice.controls")
        .background(PremiumTheme.background)
        .onAppear {
          model.refreshPermission()
          #if DEBUG
            if let diagnosticReply {
              assistant.presentDiagnostic(diagnosticReply, configuration: configuration)
            }
          #endif
          if model.isCameraQuestion {
            #if DEBUG && targetEnvironment(simulator)
              assistant.use(
                service: ConfiguredAssistantService(
                  configuration: configuration, clientOverride: AssistantTestScenario.service),
                configuration: configuration)
            #else
              assistant.use(
                service: ConfiguredAssistantService(configuration: configuration),
                configuration: configuration)
            #endif
          }
        }
        .onChange(of: assistant.reply) { previous, reply in
          if reply != nil {
            proxy.scrollTo("assistant.result", anchor: .top)
            if UIAccessibility.isVoiceOverRunning { answerFocused = true }
          } else if previous != nil {
            answerFocused = false
            proxy.scrollTo("assistant.controls", anchor: .top)
          }
        }
        .onChange(of: assistant.isLoading) { _, loading in
          if loading { proxy.scrollTo("assistant.feedback", anchor: .top) }
        }
        .onChange(of: assistant.errorMessage) { _, message in
          if let message {
            proxy.scrollTo("assistant.feedback", anchor: .top)
            if UIAccessibility.isVoiceOverRunning {
              UIAccessibility.post(notification: .announcement, argument: message)
            }
          }
        }
        .onChange(of: configuration.revision) { _, _ in
          if model.isCameraQuestion { assistant.reset() }
        }
        .onChange(of: model.state) { _, state in if state != .stopped { assistant.reset() } }
        .onDisappear {
          assistant.reset()
          model.leave()
        }
        .onChange(of: scenePhase) { _, phase in
          if phase == .active {
            model.refreshPermission()
          } else {
            assistant.reset()
            model.becameInactive()
          }
        }
      }
      if assistant.reply != nil {
        VStack(spacing: 12) {
          if dynamicTypeSize <= .large { compactSpeechControls }
          Button(dynamicTypeSize.isAccessibilitySize ? "Dismiss" : "Dismiss Answer") {
            assistant.dismissAnswer()
          }
          .accessibilityLabel("Dismiss Answer")
          .accessibilityIdentifier("assistant.dismiss")
          .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
          if dynamicTypeSize <= .large { askAnotherButton }
        }
        .padding(.horizontal, 24).padding(.vertical, 12)
        .background(PremiumTheme.background)
      }
    }
    .background(PremiumTheme.background)
    .tint(PremiumTheme.accent)
    .modifier(
      PremiumNavigationChrome(
        title: "Ask with voice", backIdentifier: "voice.back",
        onBack: {
          assistant.reset()
          model.leave()
          dismiss()
        })
    )
    .sensoryFeedback(.selection, trigger: model.state == .recording)
    .onGeometryChange(for: CGSize.self) {
      $0.size
    } action: {
      availableWidth = $0.width
      presentationHeight = $0.height
    }
  }
  private var askAnotherButton: some View {
    Button("Ask Another Question") {
      assistant.reset()
      model.cancel()
    }
    .accessibilityIdentifier("assistant.again")
    .buttonStyle(AccessibleActionStyle())
  }

  private var recordingHasError: Bool {
    [.denied, .restricted, .interrupted, .failed].contains(model.state)
  }

  private var speechLanguagePicker: some View {
    Picker("Answer voice language", selection: $assistant.speechLanguage) {
      ForEach(AnswerLanguage.allCases) { language in Text(language.title).tag(language) }
    }
    .pickerStyle(.menu).tint(PremiumTheme.accent)
    .frame(minHeight: 48)
    .accessibilityIdentifier("speech.language")
  }

  private var compactSpeechControls: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 12) {
        speechLanguagePicker
        Text(assistant.speech.message).font(.subheadline)
          .foregroundStyle(PremiumTheme.secondaryText)
          .fixedSize(horizontal: false, vertical: true)
          .accessibilityIdentifier("speech.status")
          .frame(maxWidth: .infinity, alignment: .leading)
      }
      speechActions(horizontal: true, compact: true)
    }
  }

  private var speechControls: some View {
    let horizontal = dynamicTypeSize <= .large && availableWidth >= 600
    let layout =
      horizontal
      ? AnyLayout(HStackLayout(alignment: .top, spacing: 8))
      : AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
    return VStack(alignment: .leading, spacing: 12) {
      layout {
        speechLanguagePicker
        Text(assistant.speech.message).accessibilityIdentifier("speech.status")
          .fixedSize(horizontal: false, vertical: true)
      }
      speechActions(horizontal: horizontal, compact: false)
    }.fixedSize(horizontal: false, vertical: true)
  }

  private func speechActions(horizontal: Bool, compact: Bool) -> some View {
    PremiumSpeechActions(
      horizontal: horizontal, compact: compact,
      isSpeaking: assistant.speech.isSpeaking,
      onSpeak: { assistant.speakAnswer() },
      onStop: { assistant.speech.stop() },
      onReplay: { assistant.speakAnswer() })
  }

}

#Preview("Voice · light") {
  NavigationStack { VoiceRecordingView() }
    .environmentObject(BackendConfiguration(store: MemoryBackendURLStore()))
    .preferredColorScheme(.light)
}
