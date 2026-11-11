@preconcurrency import AVFoundation
import CoreImage
import Foundation

/// One immutable in-memory snapshot. Presentation time is the camera media clock,
/// not Unix time; receivedAt is wall-clock receipt time, not exposure time.
struct CameraFrame: Sendable {
    let jpegData: Data
    let receivedAt: Date
    let presentationTimeSeconds: Double
    let width: Int
    let height: Int
}

protocol FrameJPEGEncoding: Sendable {
    func encode(_ buffer: CVPixelBuffer) -> Data?
}

struct CoreImageJPEGEncoder: FrameJPEGEncoding {
    // CIContext supports concurrent calls; reuse its resources between frames.
    private let context = CIContext(options: [.cacheIntermediates: false])
    func encode(_ buffer: CVPixelBuffer) -> Data? {
        guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        return context.jpegRepresentation(of: CIImage(cvPixelBuffer: buffer),
                                          colorSpace: colorSpace,
                                          options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.8])
    }
}

/// Delegate work runs synchronously on the dedicated serial frame queue. A short
/// lock protects lifecycle/throttle/latest state; encoding never holds the lock.
/// There is no frame history, delivery backlog, pixel-buffer retention or I/O.
final class CameraFramePipeline: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private let encoder: any FrameJPEGEncoding
    private var active = false
    private var suspended = false
    private var generation: UInt64 = 0
    private var lastSelection: TimeInterval?
    private var frame: CameraFrame?

    init(encoder: any FrameJPEGEncoding = CoreImageJPEGEncoder()) {
        self.encoder = encoder
        super.init()
    }

    var latestFrame: CameraFrame? { lock.withLock { frame } }

    func begin() {
        lock.withLock {
            generation &+= 1
            active = true
            suspended = false
            lastSelection = nil
            frame = nil
        }
    }

    func end() {
        lock.withLock {
            active = false
            generation &+= 1
            lastSelection = nil
            frame = nil
        }
    }

    /// Reject callbacks throughout an interruption, including encoding that was
    /// already in flight. Resume never enables a stopped pipeline.
    func suspend() {
        lock.withLock {
            generation &+= 1
            suspended = true
            lastSelection = nil
            frame = nil
        }
    }

    func resume() { lock.withLock { suspended = false } }

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer,
                       from connection: AVCaptureConnection) {
        autoreleasepool {
            process(sampleBuffer, uptime: ProcessInfo.processInfo.systemUptime, receivedAt: Date())
        }
    }

    // Explicit clocks make throttling deterministic in tests. No sample buffer
    // escapes this synchronous method or is enqueued for later processing.
    func process(_ sample: CMSampleBuffer, uptime: TimeInterval, receivedAt: Date) {
        let time = CMSampleBufferGetPresentationTimeStamp(sample)
        guard CMSampleBufferDataIsReady(sample), time.isNumeric,
              time.seconds.isFinite, uptime.isFinite,
              let buffer = CMSampleBufferGetImageBuffer(sample) else { return }
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        guard width > 0, height > 0 else { return }
        let token: UInt64? = lock.withLock {
            guard active, !suspended else { return nil }
            if let lastSelection, uptime - lastSelection < 1 { return nil }
            lastSelection = uptime // Limit attempts too, including encoder failures.
            return generation
        }
        guard let token else { return }
        let jpeg = encoder.encode(buffer)
        lock.withLock {
            guard active, !suspended, generation == token else { return }
            guard let jpeg, !jpeg.isEmpty else { frame = nil; return }
            frame = CameraFrame(jpegData: jpeg, receivedAt: receivedAt,
                                presentationTimeSeconds: time.seconds, width: width, height: height)
        }
    }
}
