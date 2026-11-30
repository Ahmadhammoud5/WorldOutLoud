import Combine
import Foundation

@MainActor
final class AssistantQuestionModel: ObservableObject {
    @Published private(set) var isLoading = false
    @Published private(set) var reply: AssistantReply?
    @Published private(set) var errorMessage: String?
    let speech: AnswerSpeechService
    @Published var speechLanguage: AnswerLanguage = .english {
        didSet { speech.stop() }
    }
    private var speechSubscription: AnyCancellable?
    private var service: (any AssistantServing)?
    private var task: Task<Void, Never>?
    private var generation = 0
    private var configurationSubscription: AnyCancellable?

    init(service: (any AssistantServing)? = nil, speech: AnswerSpeechService? = nil) {
        self.service = service
        self.speech = speech ?? AnswerSpeechService()
        speechSubscription = self.speech.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
    }
    #if DEBUG
    /// No draft, upload or service is needed. Never starts speech automatically.
    func presentDiagnostic(_ reply: AssistantReply, configuration: BackendConfiguration) {
        reset()
        service = nil
        configurationSubscription?.cancel()
        configurationSubscription = configuration.$revision.dropFirst().sink { [weak self] _ in self?.reset() }
        speechLanguage = AnswerLanguage.detected(reply.language) ?? .english
        self.reply = reply
    }
    #endif
    func speakAnswer() {
        guard let reply, !isLoading else { return }
        speech.speak(reply.answer, language: speechLanguage)
    }
    deinit { task?.cancel() }
    func use(service: any AssistantServing, configuration: BackendConfiguration? = nil) {
        reset(); self.service = service
        configurationSubscription?.cancel()
        configurationSubscription = configuration?.$revision.dropFirst().sink { [weak self] _ in
            // Invalidate synchronously on the main actor, before a view redraw.
            self?.reset()
        }
    }

    func send(_ draft: CameraVoiceQuestion?) {
        guard !isLoading else { return }
        reset()
        guard let draft else { errorMessage = AssistantAskError.missingMedia.localizedDescription; return }
        guard let service else { errorMessage = AssistantAskError.notConfigured.localizedDescription; return }
        isLoading = true
        let token = generation
        task = Task { [weak self] in
            do {
                let reply = try await service.ask(draft)
                guard let self, self.generation == token, !Task.isCancelled else { return }
                guard reply.isValid else { throw AssistantAskError.invalidResponse }
                self.speechLanguage = AnswerLanguage.detected(reply.language) ?? .english
                self.reply = reply; self.isLoading = false; self.task = nil
            } catch {
                guard let self, self.generation == token, !Task.isCancelled else { return }
                self.isLoading = false; self.task = nil
                if error is CancellationError {
                    self.errorMessage = "Request cancelled. You can send again while this recording remains valid."
                } else {
                    // Show only known fixed diagnostics, never arbitrary service text.
                    if let ask = error as? AskError, case .backend(let status, _) = ask {
                        self.errorMessage = AssistantAskError.backend(status).localizedDescription
                    } else {
                        self.errorMessage = (error as? AssistantAskError)?.localizedDescription
                            ?? (error as? AskError)?.localizedDescription
                            ?? (error as? VoiceError)?.localizedDescription
                            ?? AssistantAskError.invalidResponse.localizedDescription
                    }
                }
            }
        }
    }
    func cancelRequest() {
        reset()
        errorMessage = "Request cancelled. You can send again while this recording remains valid."
    }
    func reset() {
        speech.stop()
        generation += 1; task?.cancel(); task = nil
        isLoading = false; reply = nil; errorMessage = nil
    }
    func dismissAnswer() { speech.stop(); reply = nil }
}
