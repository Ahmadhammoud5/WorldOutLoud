@preconcurrency import AVFoundation
import Combine
import Foundation

enum CameraStatus: String, Sendable {
    case idle, requestingPermission, starting, running, denied, restricted
    case unavailable, simulator, interrupted, failed, stopped
}

@MainActor
protocol CameraAccess {
    var authorization: AVAuthorizationStatus { get }
    func requestPermission() async -> Bool
}

@MainActor
struct SystemCameraAccess: CameraAccess {
    var authorization: AVAuthorizationStatus { AVCaptureDevice.authorizationStatus(for: .video) }
    func requestPermission() async -> Bool {
        await AVCaptureDevice.requestAccess(for: .video)
    }
}

protocol CameraSessionControlling: AnyObject, Sendable {
    var session: AVCaptureSession { get }
    var latestFrame: CameraFrame? { get }
    func start(report: @escaping @Sendable (CameraStatus) -> Void)
    func stop()
}

// AVFoundation's reference session is bound to the preview layer on the main
// thread. All configuration, start/stop, and mutable controller state are
// confined to queue except requestGeneration (requestLock). The frame pipeline
// synchronizes its own state; the separate frame queue processes data output.
final class CameraSessionController: CameraSessionControlling, @unchecked Sendable {
    let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "org.worldoutloud.camera.session", qos: .userInitiated)
    private let frameQueue = DispatchQueue(label: "org.worldoutloud.camera.frames", qos: .utility)
    private let framePipeline = CameraFramePipeline()
    private let videoOutput = AVCaptureVideoDataOutput()
    private let requestLock = NSLock()
    private var requestGeneration: UInt64 = 0 // Protected by requestLock.
    var latestFrame: CameraFrame? { framePipeline.latestFrame }
    private var configured = false
    private var wantsRunning = false
    private var report: (@Sendable (CameraStatus) -> Void)?
    private var observers: [NSObjectProtocol] = []

    init() {
        observe(AVCaptureSession.wasInterruptedNotification) { controller in
            controller.framePipeline.suspend()
            if controller.wantsRunning { controller.report?(.interrupted) }
        }
        observe(AVCaptureSession.interruptionEndedNotification) { controller in
            if controller.wantsRunning { controller.runSession() }
        }
        observe(AVCaptureSession.runtimeErrorNotification) { controller in
            guard controller.wantsRunning else { return }
            controller.framePipeline.end()
            controller.videoOutput.setSampleBufferDelegate(nil, queue: nil)
            if controller.session.isRunning { controller.session.stopRunning() }
            controller.frameQueue.sync {} // Drain old callbacks before any retry.
            controller.configured = false
            controller.wantsRunning = false
            controller.report?(.failed)
        }
    }

    deinit {
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
    }

    func start(report: @escaping @Sendable (CameraStatus) -> Void) {
        let request = requestLock.withLock {
            requestGeneration &+= 1
            return requestGeneration
        }
        queue.async { [self] in
            let current = requestLock.withLock {
                guard requestGeneration == request else { return false }
                framePipeline.begin()
                return true
            }
            guard current else { return }
            self.report = report
            wantsRunning = true
            if !configured {
                guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
                    wantsRunning = false
                    framePipeline.end()
                    report(.unavailable)
                    return
                }
                do {
                    let input = try AVCaptureDeviceInput(device: device)
                    guard configure(input) else {
                        wantsRunning = false
                        framePipeline.end()
                        report(.failed)
                        return
                    }
                } catch {
                    wantsRunning = false
                    framePipeline.end()
                    report(.failed) // Never expose/log vendor exception details.
                    return
                }
            }
            runSession()
        }
    }

    func stop() {
        // Invalidate immediately, even while startRunning/encoding is in flight.
        requestLock.withLock {
            requestGeneration &+= 1
            framePipeline.end()
        }
        queue.async { [self] in
            wantsRunning = false
            videoOutput.setSampleBufferDelegate(nil, queue: nil)
            if session.isRunning { session.stopRunning() }
            frameQueue.sync {} // No previous visit's callback can cross a restart.
            report = nil
        }
    }

    private func configure(_ input: AVCaptureDeviceInput) -> Bool {
        dispatchPrecondition(condition: .onQueue(queue))
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        // Retry after a runtime reset replaces the old input rather than adding
        // duplicates. Configuration and startRunning never overlap.
        for existing in session.inputs { session.removeInput(existing) }
        for existing in session.outputs { session.removeOutput(existing) }
        if session.canSetSessionPreset(.high) { session.sessionPreset = .high }
        guard session.canAddInput(input) else { return false }
        session.addInput(input)
        videoOutput.alwaysDiscardsLateVideoFrames = true
        videoOutput.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
        videoOutput.setSampleBufferDelegate(framePipeline, queue: frameQueue)
        guard session.canAddOutput(videoOutput) else { return false }
        session.addOutput(videoOutput)
        // Stable portrait-oriented JPEG pixels, independent of preview rotation.
        if let connection = videoOutput.connection(with: .video),
           connection.isVideoRotationAngleSupported(90) { connection.videoRotationAngle = 90 }
        configured = true
        return true
    }

    private func runSession() {
        dispatchPrecondition(condition: .onQueue(queue))
        guard wantsRunning else { return }
        videoOutput.setSampleBufferDelegate(framePipeline, queue: frameQueue)
        framePipeline.resume()
        if !session.isRunning { session.startRunning() }
        if !session.isRunning { framePipeline.end() }
        report?(session.isRunning ? .running : .failed)
    }

    private func observe(_ name: Notification.Name,
                         action: @escaping @Sendable (CameraSessionController) -> Void) {
        observers.append(NotificationCenter.default.addObserver(forName: name, object: session, queue: nil) {
            [weak self] _ in
            guard let self else { return }
            self.queue.async { action(self) }
        })
    }
}

@MainActor
final class CameraManager: ObservableObject {
    @Published private(set) var status: CameraStatus = .idle
    private let access: any CameraAccess
    private let controller: any CameraSessionControlling
    private let isSimulator: Bool
    private var isActive = false
    private var isRequestingPermission = false
    private var generation = 0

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
