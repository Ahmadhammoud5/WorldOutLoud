@preconcurrency import AVFoundation
import ImageIO
import XCTest
@testable import WorldOutLoud

private func makeFrameSample(width: Int = 32, height: Int = 24,
                             time: CMTime = CMTime(value: 75, timescale: 10)) throws -> CMSampleBuffer {
    var pixel: CVPixelBuffer?
    XCTAssertEqual(CVPixelBufferCreate(kCFAllocatorDefault, width, height,
                                      kCVPixelFormatType_32BGRA,
                                      [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &pixel), kCVReturnSuccess)
    let buffer = try XCTUnwrap(pixel)
    CVPixelBufferLockBaseAddress(buffer, [])
    if let base = CVPixelBufferGetBaseAddress(buffer) {
        memset(base, 127, CVPixelBufferGetBytesPerRow(buffer) * height)
    }
    CVPixelBufferUnlockBaseAddress(buffer, [])
    var format: CMVideoFormatDescription?
    XCTAssertEqual(CMVideoFormatDescriptionCreateForImageBuffer(allocator: kCFAllocatorDefault,
                                                               imageBuffer: buffer, formatDescriptionOut: &format), noErr)
    var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: time, decodeTimeStamp: .invalid)
    var sample: CMSampleBuffer?
    XCTAssertEqual(CMSampleBufferCreateReadyWithImageBuffer(allocator: kCFAllocatorDefault, imageBuffer: buffer,
                                                          formatDescription: try XCTUnwrap(format),
                                                          sampleTiming: &timing, sampleBufferOut: &sample), noErr)
    return try XCTUnwrap(sample)
}

private final class TestJPEGEncoder: FrameJPEGEncoding, @unchecked Sendable {
    // These test counters are used on one worker at a time, read after it finishes.
    var calls = 0
    var result: Data? = Data([1, 2, 3])
    func encode(_ buffer: CVPixelBuffer) -> Data? { calls += 1; return result }
}

private final class BlockingJPEGEncoder: FrameJPEGEncoding, @unchecked Sendable {
    let entered = DispatchSemaphore(value: 0)
    let release = DispatchSemaphore(value: 0)
    func encode(_ buffer: CVPixelBuffer) -> Data? {
        XCTAssertFalse(Thread.isMainThread)
        entered.signal()
        guard release.wait(timeout: .now() + 5) == .success else { return nil }
        return Data([1])
    }
}

final class CameraFramePipelineTests: XCTestCase {
    func testRealJPEGDecodesWithExactDimensionsAndTimestamps() throws {
        let pipeline = CameraFramePipeline()
        pipeline.begin()
        let date = Date(timeIntervalSince1970: 1234)
        pipeline.process(try makeFrameSample(), uptime: 10, receivedAt: date)
        let frame = try XCTUnwrap(pipeline.latestFrame)
        XCTAssertEqual(frame.width, 32)
        XCTAssertEqual(frame.height, 24)
        XCTAssertEqual(frame.receivedAt, date)
        XCTAssertEqual(frame.presentationTimeSeconds, 7.5)
        XCTAssertEqual(Array(frame.jpegData.prefix(2)), [0xff, 0xd8])
        let source = try XCTUnwrap(CGImageSourceCreateWithData(frame.jpegData as CFData, nil))
        let image = try XCTUnwrap(CGImageSourceCreateImageAtIndex(source, 0, nil))
        XCTAssertEqual(image.width, frame.width)
        XCTAssertEqual(image.height, frame.height)
    }

    func testThrottleSkipsEncodingUntilOneSecondBoundary() throws {
        let encoder = TestJPEGEncoder()
        // Count conversions to prove skipped frames are not encoded.
        let counted = CameraFramePipeline(encoder: encoder)
        counted.begin()
        let sample = try makeFrameSample()
        for time in [10.0, 10.1, 10.999, 11.0, 11.5, 12.0] {
            counted.process(sample, uptime: time, receivedAt: Date())
        }
        XCTAssertEqual(encoder.calls, 3)
    }

    func testThrottleUsesMonotonicReceiptClockRatherThanMediaOrWallTime() throws {
        let encoder = TestJPEGEncoder(), pipeline = CameraFramePipeline(encoder: encoder)
        pipeline.begin()
        pipeline.process(try makeFrameSample(), uptime: 20, receivedAt: Date(timeIntervalSince1970: 100))
        pipeline.process(try makeFrameSample(time: CMTime(seconds: 999, preferredTimescale: 1000)),
                         uptime: 20.5, receivedAt: Date(timeIntervalSince1970: 5000))
        XCTAssertEqual(encoder.calls, 1)
        pipeline.process(try makeFrameSample(time: .zero), uptime: 21, receivedAt: .distantPast)
        XCTAssertEqual(encoder.calls, 2)
    }

    func testInactivePipelineNeverEncodes() throws {
        let encoder = TestJPEGEncoder(), pipeline = CameraFramePipeline(encoder: encoder)
        pipeline.process(try makeFrameSample(), uptime: 0, receivedAt: Date())
        XCTAssertEqual(encoder.calls, 0)
        XCTAssertNil(pipeline.latestFrame)
    }

    func testStopClearsAndRestartResetsThrottle() throws {
        let pipeline = CameraFramePipeline()
        let sample = try makeFrameSample()
        pipeline.begin()
        pipeline.process(sample, uptime: 10, receivedAt: Date())
        XCTAssertNotNil(pipeline.latestFrame)
        pipeline.end()
        pipeline.process(sample, uptime: 11, receivedAt: Date())
        XCTAssertNil(pipeline.latestFrame)
        pipeline.begin()
        pipeline.process(sample, uptime: 10.1, receivedAt: Date())
        XCTAssertNotNil(pipeline.latestFrame)
    }

    func testLatestFrameReplacesPreviousDimensionsAndMetadata() throws {
        let pipeline = CameraFramePipeline()
        pipeline.begin()
        pipeline.process(try makeFrameSample(), uptime: 0, receivedAt: Date())
        pipeline.process(try makeFrameSample(width: 16, height: 48, time: .zero), uptime: 1, receivedAt: .distantPast)
        let frame = try XCTUnwrap(pipeline.latestFrame)
        XCTAssertEqual(frame.width, 16)
        XCTAssertEqual(frame.height, 48)
        XCTAssertEqual(frame.presentationTimeSeconds, 0)
        XCTAssertEqual(frame.receivedAt, .distantPast)
    }

    func testInvalidMediaTimeAndClockAreSkippedBeforeEncoding() throws {
        let encoder = TestJPEGEncoder(), pipeline = CameraFramePipeline(encoder: encoder)
        pipeline.begin()
        pipeline.process(try makeFrameSample(time: .invalid), uptime: 0, receivedAt: Date())
        pipeline.process(try makeFrameSample(), uptime: .nan, receivedAt: Date())
        XCTAssertEqual(encoder.calls, 0)
        XCTAssertNil(pipeline.latestFrame)
    }

    func testEncoderFailureClearsPreviousFrameAndIsAlsoThrottled() throws {
        let encoder = TestJPEGEncoder(), pipeline = CameraFramePipeline(encoder: encoder)
        let sample = try makeFrameSample()
        pipeline.begin()
        pipeline.process(sample, uptime: 0, receivedAt: Date())
        XCTAssertNotNil(pipeline.latestFrame)
        encoder.result = nil
        pipeline.process(sample, uptime: 1, receivedAt: Date())
        pipeline.process(sample, uptime: 1.5, receivedAt: Date())
        XCTAssertNil(pipeline.latestFrame)
        XCTAssertEqual(encoder.calls, 2)
        encoder.result = Data()
        pipeline.process(sample, uptime: 2, receivedAt: Date())
        XCTAssertNil(pipeline.latestFrame)
        encoder.result = Data([1])
        pipeline.process(sample, uptime: 3, receivedAt: Date())
        XCTAssertNotNil(pipeline.latestFrame)
    }

    func testInterruptionClearsLatestAndAllowsNextFreshFrame() throws {
        let pipeline = CameraFramePipeline()
        let sample = try makeFrameSample()
        pipeline.begin()
        pipeline.process(sample, uptime: 0, receivedAt: Date())
        pipeline.suspend()
        XCTAssertNil(pipeline.latestFrame)
        pipeline.process(sample, uptime: 0.1, receivedAt: Date())
        XCTAssertNil(pipeline.latestFrame)
        pipeline.resume()
        pipeline.process(sample, uptime: 0.2, receivedAt: Date())
        XCTAssertNotNil(pipeline.latestFrame)
        pipeline.end()
        pipeline.suspend()
        pipeline.resume()
        pipeline.process(sample, uptime: 2, receivedAt: Date())
        XCTAssertNil(pipeline.latestFrame)
    }

    func testInFlightBackgroundEncodingCannotPublishAfterStopRestartOrInterruption() {
        for action in ["stop", "restart", "interrupt"] {
            let encoder = BlockingJPEGEncoder(), pipeline = CameraFramePipeline(encoder: encoder)
            pipeline.begin()
            let done = expectation(description: "background encoder completed")
            DispatchQueue(label: "test.frames").async {
                do { pipeline.process(try makeFrameSample(), uptime: 0, receivedAt: Date()) }
                catch { XCTFail("Synthetic sample creation failed") }
                done.fulfill()
            }
            XCTAssertEqual(encoder.entered.wait(timeout: .now() + 5), .success)
            if action == "interrupt" {
                pipeline.suspend()
                pipeline.resume()
            } else {
                pipeline.end()
                if action == "restart" { pipeline.begin() }
            }
            encoder.release.signal()
            wait(for: [done], timeout: 5)
            XCTAssertNil(pipeline.latestFrame)
        }
    }
}


extension CameraFramePipelineTests {
    func testLiveEncoderResizesJPEGAndMetadataTogether() throws {
        let pipeline = CameraFramePipeline(encoder: CoreImageJPEGEncoder(quality: 0.6, maxDimension: 16), minimumInterval: 0.4)
        pipeline.begin()
        pipeline.process(try makeFrameSample(width: 32, height: 24), uptime: 10, receivedAt: Date(timeIntervalSince1970: 1000))
        let frame = try XCTUnwrap(pipeline.latestFrame)
        XCTAssertEqual(frame.width,16);XCTAssertEqual(frame.height,12)
        let source = try XCTUnwrap(CGImageSourceCreateWithData(frame.jpegData as CFData,nil))
        let image = try XCTUnwrap(CGImageSourceCreateImageAtIndex(source,0,nil))
        XCTAssertEqual(image.width,16);XCTAssertEqual(image.height,12)
        pipeline.process(try makeFrameSample(),uptime:10.3,receivedAt:Date())
        XCTAssertEqual(pipeline.latestStreamingFrame?.sequence,1)
        pipeline.process(try makeFrameSample(),uptime:10.5,receivedAt:Date())
        XCTAssertEqual(pipeline.latestStreamingFrame?.sequence,2)
        pipeline.end();XCTAssertNil(pipeline.latestFrame)
    }
}
