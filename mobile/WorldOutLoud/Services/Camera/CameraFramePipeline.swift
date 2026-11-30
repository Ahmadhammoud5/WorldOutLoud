@preconcurrency import AVFoundation
import CoreImage
import Foundation

protocol FrameJPEGEncoding: Sendable {
    func encode(_ buffer: CVPixelBuffer) -> Data?
    func dimensions(width: Int, height: Int) -> (Int, Int)
    /// Encoding bounded to `maxDimension` instead of the encoder's own limit (full-detail samples).
    func encode(_ buffer: CVPixelBuffer, maxDimension: Double) -> Data?
    func dimensions(width: Int, height: Int, maxDimension: Double) -> (Int, Int)
}
extension FrameJPEGEncoding {
    func dimensions(width: Int, height: Int) -> (Int, Int) { (width, height) }
    func encode(_ buffer: CVPixelBuffer, maxDimension: Double) -> Data? { encode(buffer) }
    func dimensions(width: Int, height: Int, maxDimension: Double) -> (Int, Int) { dimensions(width: width, height: height) }
}

struct CoreImageJPEGEncoder: FrameJPEGEncoding {
    // CIContext supports concurrent calls; reuse its resources between frames.
    var quality: Double = 0.8
    var maxDimension: Double = 4096
    private let context = CIContext(options: [.cacheIntermediates: false])
    func dimensions(width: Int, height: Int) -> (Int, Int) { dimensions(width: width, height: height, maxDimension: maxDimension) }
    func dimensions(width: Int, height: Int, maxDimension: Double) -> (Int, Int) {
        let scale = min(1, maxDimension / Double(max(width,height)))
        return (max(1, Int((Double(width)*scale).rounded())),max(1, Int((Double(height)*scale).rounded())))
    }
    func encode(_ buffer: CVPixelBuffer) -> Data? { encode(buffer, maxDimension: maxDimension) }
    func encode(_ buffer: CVPixelBuffer, maxDimension: Double) -> Data? {
        guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        let source = CIImage(cvPixelBuffer: buffer)
        let scale = min(1, maxDimension / max(source.extent.width, source.extent.height))
        let image = source.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        return context.jpegRepresentation(of: image,
                                          colorSpace: colorSpace,
                                          options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: quality])
    }
}

/// Delegate work runs synchronously on the dedicated serial frame queue. A short
/// lock protects lifecycle/throttle/latest state; encoding never holds the lock.
/// There is no frame history, delivery backlog, pixel-buffer retention or I/O.
final class CameraFramePipeline: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, CameraFrameSource, @unchecked Sendable {
    private let lock = NSLock()
    private let encoder: any FrameJPEGEncoding
    private let minimumInterval: Double
    private var active = false
    private var suspended = false
    private var generation: UInt64 = 0
    private var lastSelection: TimeInterval?
    private var sample: StreamingFrame?
    private var sequence: UInt64 = 0
    /// Optional on-device privacy preview fed from the same frames (it copies nothing and works on its own queue).
    private var preview: SmoothPreviewRenderer?
    /// Full-detail encoding bound while the backend asks for detail (text seen but not yet read); nil = normal.
    private var detailDimension: Double?

    init(encoder: any FrameJPEGEncoding = CoreImageJPEGEncoder(), minimumInterval: Double = 1) {
        self.minimumInterval = minimumInterval
        self.encoder = encoder
        super.init()
    }

    var latestFrame: CameraFrame? { lock.withLock { sample?.image } }
    var latestStreamingFrame: StreamingFrame? { lock.withLock { sample } }
    func setPreview(_ renderer: SmoothPreviewRenderer?) { lock.withLock { preview = renderer } }
    func setDetail(_ dimension: Double?) { lock.withLock { detailDimension = dimension } }

    func begin() {
        lock.withLock {
            generation &+= 1
            active = true
            suspended = false
            lastSelection = nil
            self.sample = nil
        }
    }

    func end() {
        lock.withLock {
            active = false
            generation &+= 1
            lastSelection = nil
            self.sample = nil
        }
    }

    /// Reject callbacks throughout an interruption, including encoding that was
    /// already in flight. Resume never enables a stopped pipeline.
    func suspend() {
        lock.withLock {
            generation &+= 1
            suspended = true
            lastSelection = nil
            self.sample = nil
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
        let (renderer, detail, running) = lock.withLock { (preview, detailDimension, active && !suspended) }
        if running { renderer?.offer(buffer, uptime: uptime) }
        let (width,height) = detail.map { encoder.dimensions(width: CVPixelBufferGetWidth(buffer), height: CVPixelBufferGetHeight(buffer), maxDimension: $0) }
            ?? encoder.dimensions(width: CVPixelBufferGetWidth(buffer), height: CVPixelBufferGetHeight(buffer))
        guard width > 0, height > 0 else { return }
        let token: UInt64? = lock.withLock {
            guard active, !suspended else { return nil }
            if let lastSelection, uptime - lastSelection < minimumInterval { return nil }
            lastSelection = uptime // Limit attempts too, including encoder failures.
            return generation
        }
        guard let token else { return }
        let jpeg = detail.map { encoder.encode(buffer, maxDimension: $0) } ?? encoder.encode(buffer)
        lock.withLock {
            guard active, !suspended, generation == token else { return }
            guard let jpeg, !jpeg.isEmpty else { self.sample = nil; return }
            let image = CameraFrame(jpegData: jpeg, receivedAt: receivedAt,
                                presentationTimeSeconds: time.seconds, width: width, height: height)
            sequence &+= 1
            self.sample = StreamingFrame(sequence: sequence, capturedUptime: uptime, image: image)
        }
    }
}
