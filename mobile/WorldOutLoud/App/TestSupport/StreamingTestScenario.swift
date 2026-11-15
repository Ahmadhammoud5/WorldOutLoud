#if DEBUG
@preconcurrency import AVFoundation
import Foundation

enum StreamingTestScenario {
    @MainActor
    static func model(source: any CameraFrameSource, permission: @escaping @MainActor () -> Bool) -> CameraStreamingModel? {
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "--streaming-diagnostics"), args.indices.contains(index + 1),
              ["success", "retry", "connect-failure", "send-failure", "slow"].contains(args[index + 1]) else { return nil }
        let mode = args[index + 1]
        var attempts = 0
        let factory: CameraStreamingModel.TransportFactory = {
            attempts += 1
            var config = MockFrameStreamingTransport.Configuration()
            config.failConnect = mode == "connect-failure" || (mode == "retry" && attempts == 1)
            if mode == "send-failure" { config.failAfterDeliveries = 1 }
            if mode == "slow" { config.sendDelay = .seconds(3) }
            return MockFrameStreamingTransport(configuration: config)
        }
        #if targetEnvironment(simulator)
        return CameraStreamingModel(source: SyntheticStreamingSource(), transportFactory: factory,
                                    usesSyntheticFrames: true)
        #else
        return CameraStreamingModel(source: source, transportFactory: factory, permission: permission)
        #endif
    }
}

#if targetEnvironment(simulator)
/// Explicit generated samples go through the SAME JPEG pipeline, on a worker
/// queue. No AVCaptureSession is created, no camera permission is bypassed and
/// these images never become the voice-question snapshot provider.
private final class SyntheticStreamingSource: CameraFrameSource, @unchecked Sendable {
    private let pipeline = CameraFramePipeline()
    private let timer: DispatchSourceTimer
    var latestStreamingFrame: StreamingFrame? { pipeline.latestStreamingFrame }
    init() {
        let queue = DispatchQueue(label: "org.worldoutloud.streaming.synthetic", qos: .utility)
        timer = DispatchSource.makeTimerSource(queue: queue)
        pipeline.begin()
        let pipeline = pipeline
        timer.setEventHandler {
            var pixel: CVPixelBuffer?
            guard CVPixelBufferCreate(kCFAllocatorDefault, 16, 16, kCVPixelFormatType_32BGRA,
                [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &pixel) == kCVReturnSuccess,
                  let pixel else { return }
            CVPixelBufferLockBaseAddress(pixel, [])
            if let base = CVPixelBufferGetBaseAddress(pixel) { memset(base, 127, CVPixelBufferGetBytesPerRow(pixel) * 16) }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            var format: CMVideoFormatDescription?
            guard CMVideoFormatDescriptionCreateForImageBuffer(allocator: kCFAllocatorDefault,
                imageBuffer: pixel, formatDescriptionOut: &format) == noErr, let format else { return }
            let uptime = ProcessInfo.processInfo.systemUptime
            var timing = CMSampleTimingInfo(duration: .invalid,
                presentationTimeStamp: CMTime(seconds: uptime, preferredTimescale: 1000), decodeTimeStamp: .invalid)
            var sample: CMSampleBuffer?
            guard CMSampleBufferCreateReadyWithImageBuffer(allocator: kCFAllocatorDefault, imageBuffer: pixel,
                formatDescription: format, sampleTiming: &timing, sampleBufferOut: &sample) == noErr, let sample else { return }
            pipeline.process(sample, uptime: uptime, receivedAt: Date())
        }
        timer.schedule(deadline: .now(), repeating: .seconds(1))
        timer.resume()
    }
    deinit { timer.cancel(); pipeline.end() }
}
#endif
#endif
