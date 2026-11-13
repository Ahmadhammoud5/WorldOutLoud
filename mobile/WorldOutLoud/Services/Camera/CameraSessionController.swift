@preconcurrency import AVFoundation
import Foundation

protocol CameraSessionControlling: CameraFrameSource {
    var session: AVCaptureSession { get }
    var latestFrame: CameraFrame? { get }
    func start(report: @escaping @Sendable (CameraStatus) -> Void)
    func stop()
}

// Existing test/session adapters may provide preview only.
extension CameraSessionControlling {
    var latestStreamingFrame: StreamingFrame? { nil }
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
    var latestStreamingFrame: StreamingFrame? { framePipeline.latestStreamingFrame }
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
