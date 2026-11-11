import Combine
import Foundation

@MainActor
final class SnapshotQuestionModel: ObservableObject {
    @Published var question = "" { didSet { if oldValue != question { cancel() } } }
    @Published private(set) var reply: AskReply?
    @Published private(set) var errorMessage: String?
    @Published private(set) var isLoading = false
    private var client: any AskServing
    private var task: Task<Void, Never>?
    private var generation = 0

    init(client: any AskServing = AskAPIClient()) { self.client = client }
    deinit { task?.cancel() }

    func use(client: any AskServing) { cancel(); self.client = client }

    func submit(frame: CameraFrame?) {
        guard !isLoading else { return }
        reply = nil
        errorMessage = nil
        do { _ = try SnapshotValidation.question(question) }
        catch { errorMessage = error.localizedDescription; return }
        guard let frame else { errorMessage = AskError.missingFrame.localizedDescription; return }
        isLoading = true
        generation += 1
        let token = generation, text = question, client = client
        task = Task { [weak self] in
            do {
                let result = try await client.ask(frame: frame, question: text)
                guard let self, self.generation == token, !Task.isCancelled else { return }
                self.reply = result
                self.isLoading = false
                self.task = nil
            } catch {
                guard let self, self.generation == token else { return }
                self.isLoading = false
                self.task = nil
                if !(error is CancellationError) { self.errorMessage = error.localizedDescription }
            }
        }
    }

    func cancel() {
        generation += 1
        task?.cancel()
        task = nil
        isLoading = false
        reply = nil
        errorMessage = nil
    }
}
