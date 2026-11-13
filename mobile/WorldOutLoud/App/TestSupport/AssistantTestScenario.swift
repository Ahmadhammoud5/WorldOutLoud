#if DEBUG
import Foundation

// No microphone, file reads, sockets or backend. Multipart/file validation is
// tested separately with generated AAC/JPEG and intercepted transport.
enum AssistantTestScenario {
    #if targetEnvironment(simulator)
    static var service: (any AssistantServing)? {
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "--assistant-test"), args.indices.contains(index + 1) else { return nil }
        return Mock(mode: args[index + 1])
    }
    #endif

    /// Explicit offline answer fixtures for native speech on Debug devices.
    static func speechDiagnostic(arguments: [String] = ProcessInfo.processInfo.arguments) -> AssistantReply? {
        guard let index = arguments.firstIndex(of: "--tts-diagnostics"),
              arguments.indices.contains(index + 1),
              let language = AnswerLanguage(rawValue: arguments[index + 1]) else { return nil }
        let question: String
        let answer: String
        switch language {
        case .english:
            question = "What does this example describe?"
            answer = "Test data. This fictional example describes a library entrance with a door and a sign. It is not a description of your surroundings."
        case .french:
            question = "Que décrit cet exemple ?"
            answer = "Données de test. Cet exemple fictif décrit une entrée de bibliothèque avec une porte et un panneau. Il ne décrit pas votre environnement actuel."
        case .arabic:
            question = "ماذا يصف هذا المثال؟"
            answer = "بيانات اختبار. يصف هذا المثال الخيالي مدخل مكتبة وبابًا ولافتة. هذا ليس وصفًا لمحيطك الحالي."
        }
        return AssistantReply(question: question, language: language.rawValue, answer: answer,
            speech_model: "offline-fixture", vision_model: "offline-fixture",
            transcription_seconds: 0, retrieval_seconds: 0, answering_seconds: 0, total_seconds: 0)
    }

    #if targetEnvironment(simulator)
    private actor Mock: AssistantServing {
        let mode: String
        var attempts = 0
        init(mode: String) { self.mode = mode }
        func ask(_ draft: CameraVoiceQuestion) async throws -> AssistantReply {
            attempts += 1
            try await Task.sleep(for: .seconds(mode == "loading" ? 30 : 1))
            if mode == "error" || (mode == "retry" && attempts == 1) { throw AssistantAskError.backend(503) }
            if mode == "timeout" { throw AskError.timeout }
            return AssistantReply(question: "What is in this test snapshot?", language: "en",
                answer: "Mock AI answer: a red test square.", speech_model: "mock-speech", vision_model: "mock-vision",
                transcription_seconds: 0.1, retrieval_seconds: 0, answering_seconds: 0.2, total_seconds: 0.3)
        }
    }
    #endif
}
#endif
