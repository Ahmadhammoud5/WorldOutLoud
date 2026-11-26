@preconcurrency import AVFoundation
import Combine
import Foundation

@MainActor
final class CameraManager: ObservableObject {
    @Published private(set) var status: CameraStatus = .idle
    private let access: any CameraAccess
    private let controller: any CameraSessionControlling
    private let isSimulator: Bool
    private var isActive = false
    private var isRequestingPermission = false
    private var generation = 0

    var frameSource: any CameraFrameSource { controller }
    var hasCameraPermission: Bool { access.authorization == .authorized }
    var session: AVCaptureSession { controller.session }
    var latestFrame: CameraFrame? { controller.latestFrame }

    nonisolated static var runningInSimulator: Bool {
        #if targetEnvironment(simulator)
        true
        #else
        false
        #endif
    }

    init(access: any CameraAccess = SystemCameraAccess(),
         controller: any CameraSessionControlling = CameraSessionController(),
         isSimulator: Bool = CameraManager.runningInSimulator) {
        self.access = access
        self.controller = controller
        self.isSimulator = isSimulator
    }

    deinit { controller.stop() }

    func start() {
        guard !isActive else { return }
        isActive = true
        generation += 1
        let token = generation
        if isSimulator {
            status = simulatorStatus
            return
        }
        if isRequestingPermission {
            status = .requestingPermission
            return
        }
        switch access.authorization {
        case .authorized:
            beginSession(token: token)
        case .denied:
            status = .denied
        case .restricted:
            status = .restricted
        case .notDetermined:
            status = .requestingPermission
            guard !isRequestingPermission else { return }
            isRequestingPermission = true
            Task { [weak self, access] in
                let granted = await access.requestPermission()
                guard let self else { return }
                self.isRequestingPermission = false
                // A system permission sheet can make the scene inactive. Reuse
                // its outstanding request across re-entry instead of prompting
                // twice, and only start for the currently active visit.
                guard self.isActive else { return }
                if granted { self.beginSession(token: self.generation) }
                else { self.status = access.authorization == .restricted ? .restricted : .denied }
            }
        @unknown default:
            status = .failed
        }
    }

    func orient(_ angle: Double) { controller.orient(angle) }
    func setPreview(_ renderer: SmoothPreviewRenderer?) { controller.setPreview(renderer) }
    func setDetail(_ dimension: Double?) { controller.setDetail(dimension) }

    func stop() {
        guard isActive else { return }
        isActive = false
        generation += 1
        controller.stop()
        status = .stopped
    }

    func retry() {
        stop()
        start()
    }

    private func beginSession(token: Int) {
        status = .starting
        controller.start { [weak self] newStatus in
            Task { @MainActor [weak self] in
                guard let self, self.isActive, self.generation == token else { return }
                self.status = newStatus
            }
        }
    }

    private var simulatorStatus: CameraStatus {
        // UI-test-only error scenarios never enable a fake preview or bypass a
        // device's real camera permission. This code is absent from device builds.
        #if DEBUG && targetEnvironment(simulator)
        let arguments = ProcessInfo.processInfo.arguments
        if let index = arguments.firstIndex(of: "--camera-test-state"),
           arguments.indices.contains(index + 1),
           let value = CameraStatus(rawValue: arguments[index + 1]),
           [.denied, .restricted, .unavailable, .failed, .interrupted].contains(value) {
            return value
        }
        #endif
        return .simulator
    }
}

// Presentation copy belongs to the camera view model, independent of SwiftUI.
extension CameraManager {
    var statusTitle: String {
        switch status {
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

    var statusMessage: String {
        switch status {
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
