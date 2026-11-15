import Combine
import Foundation

@MainActor
struct ConfiguredAssistantService: AssistantServing {
    let configuration: BackendConfiguration
    // Injection is used by Simulator UI tests; production resolves the real client.
    var clientOverride: (any AssistantServing)?

    func ask(_ draft: CameraVoiceQuestion) async throws -> AssistantReply {
        guard let url = configuration.baseURL else { throw AssistantAskError.notConfigured }
        let token = configuration.revision
        let client = clientOverride ?? AssistantAPIClient(baseURL: url, transport: configuration.authorizedTransport,
            useStreamEvidence: configuration.streamingCredentials != nil && configuration.useStreamEvidence,
            automaticMemory: configuration.useStreamEvidence && configuration.useMemoryQuestions)
        let task = Task { try await client.ask(draft) }
        let subscription = configuration.$revision.dropFirst().sink { _ in task.cancel() }
        defer { subscription.cancel() }
        return try await withTaskCancellationHandler {
            let reply = try await task.value
            guard configuration.revision == token, !Task.isCancelled else { throw CancellationError() }
            return reply
        } onCancel: { task.cancel() }
    }
}
