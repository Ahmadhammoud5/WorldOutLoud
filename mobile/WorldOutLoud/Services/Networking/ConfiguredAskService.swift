import Combine
import Foundation

@MainActor
struct ConfiguredAskService: AskServing {
    let configuration: BackendConfiguration
    func ask(frame: CameraFrame, question: String) async throws -> AskReply {
        let token = configuration.revision
        let client = AskAPIClient(baseURL: configuration.baseURL, transport: configuration.authorizedTransport)
        let task = Task { try await client.ask(frame: frame, question: question) }
        let subscription = configuration.$revision.dropFirst().sink { _ in task.cancel() }
        defer { subscription.cancel() }
        return try await withTaskCancellationHandler {
            let reply = try await task.value
            guard configuration.revision == token else { throw CancellationError() }
            return reply
        } onCancel: { task.cancel() }
    }
}
